"""Serve the chapter acceptance artifact and its local Python runtime."""
import argparse
from http.server import ThreadingHTTPServer

from verify_chapter8_browser import Handler

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8766)
    args = parser.parse_args()
    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    print(f'http://127.0.0.1:{args.port}/chapter8-sections-8.1-8.2.html', flush=True)
    server.serve_forever()
