#!/usr/bin/env python3
# License: GNU Affero General Public License v3 or later
# A copy of GNU AGPL v3 should have been included in this software package in LICENSE.txt.
"""Clean up old antiSMASH results"""
import argparse
import math
import os
import time

import redis

from .core import run


def main():
    """Parse the command line, connect to the database, delete old entries"""
    default_db = os.getenv('ASCLEAN_DB', "redis://localhost:6379/0")
    default_workdir = os.getenv('ASCLEAN_WORKDIR', "upload")
    parser = argparse.ArgumentParser()
    parser.add_argument('--db',
            help="URI of the database containing the job queue (default: %(default)s)",
            default=default_db)
    parser.add_argument('-w', '--workdir',
            help="Path to working directory that contains the uploaded sequences (default: %(default)s)",
            default=default_workdir)
    parser.add_argument('--from-db', dest="from_db",
            action="store_true", default=True,
            help="Use the information from the jobs:completed list in Redis")
    parser.add_argument('--from-directory', dest="from_db",
            action="store_false",
            help="Crawl the workdir and do a database lookup based on that")
    parser.add_argument('-n', '--dry-run',
            action="store_true", default=False,
            help="Dry run only, don't change any files or DB entries")
    parser.add_argument('--failed-timeout', type=int, default=7,
            help="Timeout for failed jobs in days (default: %(default)s)")
    parser.add_argument('--done-timeout', type=int, default=30,
            help="Timeout for completed jobs in days (default: %(default)s)")
    parser.add_argument('--max-age-minutes', type=float,
            help="Retention in minutes since the last change for completed and failed jobs; overrides day timeouts")
    parser.add_argument('--interval', type=int, default=0,
            help="Repeat cleanup every this many seconds; 0 runs once (default: %(default)s)")
    parser.add_argument('--name', default='as-clean',
            help="Name of the Redis client connection (default: %(default)s)")
    options = parser.parse_args()
    if options.interval < 0:
        parser.error('--interval must be non-negative')
    if options.max_age_minutes is not None and (
            not math.isfinite(options.max_age_minutes) or options.max_age_minutes <= 0):
        parser.error('--max-age-minutes must be positive and finite')

    redis_store = redis.StrictRedis.from_url(options.db, encoding="utf-8", encoding_errors="ignore",
                                            decode_responses=True, client_name=options.name)
    try:
        while True:
            run(options, redis_store)
            if options.interval == 0:
                break
            time.sleep(options.interval)
    finally:
        redis_store.close()


if __name__ == "__main__":
    main()
