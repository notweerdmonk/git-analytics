import os
from wsgiref.simple_server import make_server

from git import InvalidGitRepositoryError

from git_analytics.factory import build_engine
from git_analytics.web_app import create_web_app


def run():
    try:
        path_repo = os.getenv("PATH_REPO", ".")
        engine = build_engine(path_repo, include_file_stats=True)
    except InvalidGitRepositoryError:
        print("Error: Current directory is not a git repository.")
        return

    web_app = create_web_app(engine=engine)

    with make_server("", 8000, web_app) as httpd:
        print("Web service started at http://localhost:8000/")
        print("Press Ctrl+C to stop.")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nStopping by Ctrl+C...")
        finally:
            httpd.server_close()
            print("Web service stopped")


if __name__ == "__main__":
    run()
