from collections.abc import Callable
from datetime import date, datetime
from functools import partial
from pathlib import Path

from igcleanup.driver.types import PageLoadError
from igcleanup.jobs.engine import (
    MAX_CONSECUTIVE_ACTION_FAILURES,
    MSG_ACTIONS_FAILING,
    MSG_CONNECTION,
    MSG_DONE_TODAY,
    BaseJob,
)
from igcleanup.storage.accounts import Account, AccountRepo
from igcleanup.storage.backup import read_backup, write_backup
from igcleanup.storage.jobs import Job, JobRepo

MAX_CONSECUTIVE_LOAD_ERRORS = 3
MSG_NO_BACKUP = (
    "The backup file for this run is missing, so the run was stopped. "
    "Check your ticks and start the unfollow again."
)


def prepare_unfollow(conn, backups_dir: Path, now: Callable[[], datetime]) -> tuple[Job, Path]:
    targets = AccountRepo(conn).targets()
    if not targets:
        raise ValueError("Nothing selected")
    path = write_backup(backups_dir, targets, now())
    job = JobRepo(conn).create("unfollow", total=len(targets), started_at=now(), source=str(path))
    return job, path


class UnfollowJob(BaseJob):
    def __init__(self, *args, today: Callable[[], date] = date.today, **kwargs):
        super().__init__(*args, **kwargs)
        self.today = today

    def _cap_reached(self) -> bool:
        return self.events.count_on(self.today()) >= self.settings.daily_action_cap

    def _remaining(self) -> list[Account]:
        """Ticked accounts of this run. Its backup is the list the user confirmed; accounts
        ticked since then wait for a run, and a backup, of their own."""
        source = self.jobs.get(self.job_id).source
        if not source or not Path(source).is_file():
            raise RuntimeError(MSG_NO_BACKUP)
        confirmed = {row.username for row in read_backup(Path(source))}
        return [a for a in self.accounts.targets() if a.username in confirmed]

    async def _run(self) -> None:
        await self.ensure_same_account()
        total = self.jobs.get(self.job_id).total
        remaining = self._remaining()
        done = total - len(remaining)
        self.set_state("running", done=done)

        load_errors = failures = 0
        for acct in remaining:
            if self.check_pause():
                return
            if not self.accounts.is_target(acct.username):
                continue  # unticked or kept while this run was going
            if self._cap_reached():
                self.set_state("paused", message=MSG_DONE_TODAY)
                return
            await self.pacer.before_action(
                self.seconds_since_last_action(),
                on_wait=lambda secs, done=done: self.set_state(
                    "running", done=done, message=f"Next unfollow in about {round(secs)} seconds"
                ),
            )
            # A pause request cuts the wait short, and ticks can change during it: look again.
            if self.check_pause():
                return
            if not self.accounts.is_target(acct.username):
                continue
            self.set_state("running", done=done, message=None)
            try:
                succeeded = await self.act_with_retry(
                    partial(self.driver.unfollow, acct.username),
                    partial(self.accounts.is_target, acct.username),
                )
            except PageLoadError:
                load_errors += 1
                if load_errors >= MAX_CONSECUTIVE_LOAD_ERRORS:
                    self.set_state("paused", message=MSG_CONNECTION)
                    return
                continue
            load_errors = 0
            if succeeded is None:
                if self.check_pause():
                    return
                continue  # unticked before the retry
            if succeeded:
                failures = 0
                stamp = self.now()
                self.events.record(self.job_id, acct.username, "unfollow", stamp)
                self.accounts.mark_unfollowed(acct.username, stamp)
                self.log_action(f"unfollowed @{acct.username}")
            else:
                if acct.status != "gone":  # those are expected to fail and say nothing of a block
                    failures += 1
                self.accounts.set_status(acct.username, "error")
                self.log_action(f"could not unfollow @{acct.username}")
                self.accounts.set_selected([acct.username], False)
            done += 1
            self.set_state("running", done=done, current=acct.username)
            if failures >= MAX_CONSECUTIVE_ACTION_FAILURES:
                self.set_state("paused", message=MSG_ACTIONS_FAILING)
                return

        if any(self.accounts.is_target(a.username) for a in remaining):
            self.set_state("paused", message=MSG_CONNECTION, done=done)
        else:
            self.set_state("done", done=done)
