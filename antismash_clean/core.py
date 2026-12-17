import glob
from datetime import UTC, datetime, timedelta
from os import path
from shutil import rmtree

from antismash_models.job import SyncJob as Job

TERMINAL_QUEUES = ('jobs:completed', 'jobs:failed', 'jobs:manual')


def run(options, redis_store):
    """Run the cleanup process"""
    if options.from_db:
        from_db(options, redis_store)
    else:
        from_dir(options, redis_store)


def from_db(options, redis_store):
    """Run the cleanup based on info from the database"""
    counter = 0
    jobs = dict.fromkeys(job_id for queue in TERMINAL_QUEUES
                         for job_id in redis_store.lrange(queue, 0, -1)[::-1])
    for job_id in jobs:
        job = Job(redis_store, job_id).fetch()

        if should_remove_job(options, job):
            remove_job(options, redis_store, job)
            counter += 1
            continue

        if job.state == 'removed':
            dirname = path.join(options.workdir, job.job_id)
            remove_stale_dir(options, dirname)
    print("Removed", counter, "jobs")


def from_dir(options, redis_store):
    """Run the cleanup by crawling the work dir and doing database lookups based on that"""
    dirs_to_check = glob.glob(path.join(options.workdir, '*-*-*'))
    for dirname in dirs_to_check:
        dir_id = path.basename(dirname)
        job_key = f'job:{dir_id}'
        if not redis_store.exists(job_key):
            print(f"Can't find job {dir_id}, removing stale dir")
            remove_stale_dir(options, dirname)
            continue
        job = Job(redis_store, dir_id).fetch()
        if should_remove_job(options, job):
            remove_job(options, redis_store, job)
            continue
        print("Not removing job ", job.uid)


def should_remove_job(options, job):
    """check if jobs should be removed"""
    failed_timeout = timedelta(days=options.failed_timeout)
    done_timeout = timedelta(days=options.done_timeout)
    if getattr(options, 'max_age_minutes', None) is not None:
        failed_timeout = done_timeout = timedelta(minutes=options.max_age_minutes)
    now = datetime.now(UTC)
    last_changed = job.last_changed
    # Older model releases returned naive UTC timestamps.
    if last_changed.tzinfo is None:
        last_changed = last_changed.replace(tzinfo=UTC)

    if job.state in ('running', 'pending'):
        return False
    if job.state == 'done':
        return not now - last_changed < done_timeout
    if job.state == 'failed':
        return not now - last_changed < failed_timeout

    return False


def remove_job(options, redis_store, job):
    """Remove a job's working directory and set the job status to removed"""
    print(f"Removing job {job.job_id} ending with status {job.state!r} on {job.last_changed}")
    if not options.dry_run:
        rmtree(path.join(options.workdir, job.job_id), ignore_errors=True)
        job.status = f"removed: {job.state}: {job.status}"
        job.state = "removed"
        job.commit()
        for queue in TERMINAL_QUEUES:
            redis_store.lrem(queue, 0, job.job_id)
        redis_store.lpush('jobs:removed', job.job_id)


def remove_stale_dir(options, dirname):
    """Remove a stale job directory"""
    if path.exists(dirname):
        print(f"Removing stale directory for job {dirname}")
        if not options.dry_run:
            rmtree(dirname)
