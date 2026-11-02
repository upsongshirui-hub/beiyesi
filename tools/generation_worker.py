"""Run the dedicated Word/video worker against an explicitly configured site."""
import argparse
import asyncio
import os
from pathlib import Path
import signal
import socket
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--once', action='store_true', help='Claim at most one queued job; may call paid providers')
    parser.add_argument('--check', action='store_true', help='Only check this host worker heartbeat; no job execution')
    parser.add_argument('--ack-stopped', metavar='JOB_ID', help='Acknowledge that old executor AND children have stopped; never enqueues')
    parser.add_argument('--confirm-stopped', action='store_true', help='Required with --ack-stopped after checking old processes')
    args = parser.parse_args()
    if sum([args.once, args.check, bool(args.ack_stopped)]) > 1:
        parser.error('Choose only one operation')
    if args.ack_stopped and not args.confirm_stopped:
        parser.error('--ack-stopped requires --confirm-stopped after checking the old process tree')
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT/'backend'))
    from start_platform import load_env_file
    load_env_file(ROOT/'backend/.env')
    os.environ.setdefault('DATABASE_URL', 'sqlite:///./backend/data/jinke.db')
    os.environ['JINKE_PROCESS_ROLE'] = 'worker'
    from app.config import Settings
    settings = Settings()
    if settings.generation_execution != 'worker':
        parser.error('Set JINKE_GENERATION_EXECUTION=worker for the web service and worker first')
    worker_id = os.getenv('JINKE_WORKER_ID') or socket.gethostname()
    if args.check or args.ack_stopped:
        from app.db import configure_database
        from app.generation_queue import JobRepository
        holder = SimpleNamespace(state=SimpleNamespace())
        configure_database(holder, settings)
        repository = JobRepository(holder.state.engine, initialize=False)
        if args.ack_stopped:
            repository.acknowledge_stopped(args.ack_stopped)
            print('已记录旧执行器停止确认；任务保持原状态，教师可手动继续。未提交任何生成。')
            return 0
        return 0 if repository.healthy(worker_id) else 1
    from app.main import app
    from app.generation_worker import GenerationWorker
    async def run():
        worker = GenerationWorker(app, worker_id)
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, lambda *_: loop.call_soon_threadsafe(worker.stop.set))
        if args.once:
            await worker.run_once()
        else:
            await worker.run()
    asyncio.run(run())
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
