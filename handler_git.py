
import config

import logging
import shutil

from pathlib import Path
from urllib.parse import urlparse, urlunparse, ParseResult
from git import Repo, GitCommandError, InvalidGitRepositoryError


####################################################################################################

logger = logging.getLogger(
    config.FEATURE__LOGGING__BASE_NAME).getChild(__name__)

# logger = logging.getLogger(__name__)

####################################################################################################


def _append_file_change(changed_files: list[Path], file_path, change_string) -> list[Path]:
    def _in_watched_folder(p: Path) -> bool:
        for sub_folder in config.COMPOSE_SUBFOLDERS:
            # logger.debug(sub_folder, "  \t", p)
            if p.is_relative_to(sub_folder):
                return True

        return False

    ########################################
    file_path = Path(file_path)
    if _in_watched_folder(file_path):
        changed_files.append((file_path, change_string))

    return changed_files


####################################################################################################
def _load_last_commit_hash():
    if config.PATH_FILE_COMMIT_HASH.exists():
        with config.PATH_FILE_COMMIT_HASH.open('r') as f:
            previous_commit = f.read().strip()
        return previous_commit

    return None


def _write_last_commit_hash(commit_hahs: str):
    if config.FEATURE__DEV__WRITE_COMMIT_HASH:
        with config.PATH_FILE_COMMIT_HASH.open('w') as f:
            f.write(commit_hahs)


def _clone_repo(repo_url, repo_dir: Path):
    # Clone the repository if it doesn't exist
    if hasattr(config, "GIT_BRANCH") and len(config.GIT_BRANCH.strip()) > 1:
        Repo.clone_from(repo_url, repo_dir, branch=config.GIT_BRANCH)
    else:
        Repo.clone_from(repo_url, repo_dir)

    # Save the initial commit hash

    # ? repo is always cloned
    # repo = Repo(repo_dir)
    # _write_last_commit_hash(repo.head.commit.hexsha)
    # # On the first clone, list all files as 'added'
    # for file_path in repo.head.commit.tree.traverse():
    #     # Only include files (not directories)
    #     if file_path.type == 'blob':
    #         changed_files = _append_file_change(
    #             changed_files, file_path.path, "added")
    #         # changed_files.append((file_path.path, 'added'))

    logger.debug(f"finnished cloning repository")
    # logger.debug(f"Cloned repository from '{config.GIT_URL}' into '{repo_dir}'")


def _pull_repo(repo_dir: Path):
    """Currently not used"""
    raise NotImplementedError("The pull methode is currently not in use")

    changed_files = []

    repo = Repo(repo_dir)
    if not repo.bare:
        previous_commit = _load_last_commit_hash()

        # Pull the latest changes
        origin = repo.remotes.origin
        origin.pull()

        # Get the latest commit after pull
        latest_commit = repo.head.commit

        if previous_commit:
            # Compare with the last known commit
            for diff in latest_commit.diff(previous_commit):
                # changed_files.append((diff.a_path, diff.change_type))

                if diff.change_type == 'A':
                    # changed_files.append((diff.a_path, 'added'))
                    changed_files = _append_file_change(
                        changed_files, diff.a_path, "added")
                elif diff.change_type == 'M':
                    # changed_files.append((diff.a_path, 'modified'))
                    changed_files = _append_file_change(
                        changed_files, diff.a_path, "modified")
                elif diff.change_type == 'D':
                    # changed_files.append((diff.a_path, 'deleted'))
                    changed_files = _append_file_change(
                        changed_files, diff.a_path, "deleted")
        else:
            # If no previous commit exists, list all files as 'added'
            for file_path in repo.head.commit.tree.traverse():
                # Only include files (not directories)
                if file_path.type == 'blob':
                    # changed_files.append((file_path.path, 'added'))
                    changed_files = _append_file_change(
                        changed_files, file_path.path, "added")

        # Save the latest commit hash for future comparisons

        _write_last_commit_hash(repo.head.commit.hexsha)

        return f"Updated the existing repository in '{repo_dir}'", changed_files
    else:
        logger.critical(
            f"The repository in '{repo_dir}' is bare. Bare repos are currently not supported")
        raise NotImplementedError(
            f"The repository in '{repo_dir}' is bare. Bare repos are currently not supported")
        return f"The repository in '{repo_dir}' is bare.", changed_files


def _get_changed_files(repo_dir: Path):
    changed_files = []

    repo = Repo(repo_dir)
    previous_commit = _load_last_commit_hash()
    latest_commit = repo.head.commit

    if previous_commit:
        # Compare with the last known commit
        for diff in latest_commit.diff(previous_commit):
            # changed_files.append((diff.a_path, diff.change_type))

            if diff.change_type == 'A':
                # changed_files.append((diff.a_path, 'added'))
                changed_files = _append_file_change(
                    changed_files, diff.a_path, "added")
            elif diff.change_type == 'M':
                # changed_files.append((diff.a_path, 'modified'))
                changed_files = _append_file_change(
                    changed_files, diff.a_path, "modified")
            elif diff.change_type == 'D':
                # changed_files.append((diff.a_path, 'deleted'))
                changed_files = _append_file_change(
                    changed_files, diff.a_path, "deleted")
    else:
        # If no previous commit exists, list all files as 'added'
        for file_path in repo.head.commit.tree.traverse():
            # Only include files (not directories)
            if file_path.type == 'blob':
                # changed_files.append((file_path.path, 'added'))
                changed_files = _append_file_change(
                    changed_files, file_path.path, "added")

    # Save the latest commit hash for future comparisons

    _write_last_commit_hash(repo.head.commit.hexsha)

    return changed_files


def _update_repo(repo_url, repo_dir):
    """
    Clones a Git repository if it doesn't exist locally. 
    If it exists, pulls the latest changes and returns a list of changed files since the last update.
    If no previous commit is found, lists all files in the repo as added.

    Args:
    repo_url (str): The URL of the git repository to clone or update.
    repo_dir (str): The local directory to clone into or pull from.

    Returns:
    tuple: A message indicating whether the repository was cloned or updated,
           and a list of changed files with their statuses (added, modified, deleted).
    """
    repo_dir = Path(repo_dir)  # Convert the directory to a Path object
    logger.debug(f"Last commit hash saved is: {_load_last_commit_hash()}")

    if repo_dir.exists():
        logger.debug(f"Removing old repo folder from: {repo_dir}")
        if repo_dir.is_dir():
            shutil.rmtree(repo_dir)

        else:
            raise ValueError(
                f"The set 'repo_dir' path is not a directory: {repo_dir}"
            )

    _clone_repo(repo_url, repo_dir)

    changed_files = _get_changed_files(repo_dir)

    return changed_files


####################################################################################################
####################################################################################################

def _add_credentials_to_url(url, username, password):
    parsed_url: ParseResult = urlparse(url)

    # Construct netloc with username and password
    new_netloc = f"{username}:{password}@{parsed_url.netloc}"

    # Rebuild the URL with the new credentials
    new_url = parsed_url._replace(netloc=new_netloc)

    # Return the reconstructed URL
    return urlunparse(new_url)


def load_git_repo() -> list[Path, str]:
    repo_url = _add_credentials_to_url(
        url=config.GIT_URL,
        username=config.GIT_USER,
        password=config.GIT_PASS
    )

    repo_url_censored = _add_credentials_to_url(
        url=config.GIT_URL,
        username=config.GIT_USER,
        password=f"{config.GIT_PASS[:20]}{'*'*20}"
    )

    # repo_dir = Path(__file__).parent.joinpath(config.GIT_BASE_FOLDER)
    repo_dir = config.PATH_FOLDER_GIT_BASE

    logger.info(f"Loading Git Repo")
    logger.info(f"\tfrom: {repo_url_censored}")
    logger.info(f"\tto:   {repo_dir.absolute()}")
    # logger.info(f"Loading Git Repo \n\tfrom: {repo_url_censored}\n\tfrom: {repo_dir.absolute()}")

    changes = _update_repo(repo_url, repo_dir)
    changes = [(config.PATH_FOLDER_GIT_BASE.joinpath(change[0]), change[1])
               for change in changes]

    if changes:
        # logger.debug("Changed files:")
        _change_str = "Git file changes:\n"

        for file, status in changes:
            _change_str = _change_str + \
                f"{' '*4}{str(file.relative_to(config.PATH_FOLDER_GIT_BASE)):<15}: {status}\n"

        logger.debug(_change_str)

    else:
        logger.debug("No changes detected.")

    return changes
