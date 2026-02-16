import logging.handlers
import config
import handler_git
from handler_docker_class import Stack_Handler
import handler_compose_stack

from pathlib import Path

import logging

# ! TODO add deploy priority


####################################################################################################
# Logging
####################################################################################################

logger = logging.getLogger(config.FEATURE__LOGGING__BASE_NAME)


def setup_logger():
    class MyBaseFormatter(logging.Formatter):
        format_base = "%(asctime)s - %(levelname)-10s - %(name)-40s - %(message)s"
        format_debug = "%(asctime)s - %(levelname)-10s - %(name)-40s - {%(filename)s:%(lineno)d} %(message)s"

        FORMATS = {
            logging.DEBUG:  format_debug,
            logging.INFO: format_base,
            logging.WARNING:  format_base,
            logging.ERROR:  format_base,
            logging.CRITICAL:  format_base
        }

        def format(self, record):
            log_fmt = self.FORMATS.get(record.levelno)
            formatter = logging.Formatter(log_fmt)
            return formatter.format(record)

    class ColoredFormatter(MyBaseFormatter):

        grey = "\x1b[38;20m"
        blue = "\x1b[34;20m"
        yellow = "\x1b[33;20m"
        red = "\x1b[31;20m"
        bold_red = "\x1b[31;1m"
        reset = "\x1b[0m"

        FORMATS = {
            logging.DEBUG: grey + MyBaseFormatter.format_debug + reset,
            logging.INFO: blue + MyBaseFormatter.format_base + reset,
            logging.WARNING: yellow + MyBaseFormatter.format_base + reset,
            logging.ERROR: red + MyBaseFormatter.format_base + reset,
            logging.CRITICAL: bold_red + MyBaseFormatter.format_base + reset
        }

    logger.setLevel(logging.DEBUG)  # ! DO NOT CHANGE LEVEL HERE
    # ? change level on the appropriate handler (Console or file)

    ##################################################
    # ? console log output
    ##################################################
    logging_level = logging.getLevelNamesMapping().get(config.LOGGING_LEVEL.upper())
    ch = logging.StreamHandler()
    ch.setLevel(logging_level)  # ! <-- change here
    ch.setFormatter(ColoredFormatter())

    logger.addHandler(ch)

    ##################################################
    # ? rotating log file
    ##################################################
    _create_log_file_handler(
        filename=config.LOGGING_FILE_PATH,
        log_level=logging_level,  # same level as console output
        backupCount=2,
        # format_string='%(asctime)s - %(levelname)-10s - %(name)s - %(message)s',
        formatter=MyBaseFormatter()
    )

    ##################################################

    logger.info("-"*60)
    logger.info("Starting app")
    logger.info("-"*60)

    logger.debug("test debug")
    logger.info("test info")
    logger.warning("test warning")
    logger.error("test error")
    logger.critical("test critical")


def _create_log_file_handler(filename: str,
                             log_level=logging.DEBUG,
                             format_string: str = '%(asctime)s - %(levelname)-10s - %(name)s - {%(filename)s:%(lineno)d} - %(message)s',
                             formatter: logging.Formatter = None,
                             maxBytes: int = 10_000_000,  # 10MB
                             backupCount: int = 2
                             ):
    """create and attach a file Handler to the main logger

    for entry formatting the `formatter` object is used, if None is provided `format_string` is used to create a simple formatter

    Parameters
    ----------
    filename : str
        _description_
    log_level : _type_, optional
        _description_, by default logging.DEBUG
    format_string : _type_, optional
        _description_, by default '%(asctime)s - %(levelname)-10s - %(name)s - {%(filename)s:%(lineno)d} - %(message)s'
    formatter : logging.Formatter, optional
        _description_, by default None
    maxBytes : int, optional
        _description_, by default 500_000_000
    backupCount : int, optional
        _description_, by default 2
    """

    rfh = logging.handlers.RotatingFileHandler(
        filename=filename,
        maxBytes=maxBytes,
        backupCount=backupCount
    )

    rfh.setFormatter(
        formatter
        if formatter is not None
        else logging.Formatter(format_string)
    )
    rfh.setLevel(log_level)

    logger.addHandler(rfh)


####################################################################################################
# check config is valid
####################################################################################################
def validate_config():
    # BASE_PATH = Path(__file__).parent.absolute()

    def _validate_path(varname, enforce_in_base_path=True):
        path = getattr(config, varname)
        # print(path)
        try:
            path = Path(path)
        except TypeError:
            raise TypeError(
                f"'config.{varname}' must be convertable to a `pathlib.Path` object")

        if enforce_in_base_path and not path.is_relative_to(config.PATH_FOLDER_BASE):
            raise ValueError(
                f"the path 'config.{varname}' must be inside script base path ('{config.PATH_FOLDER_BASE}')"
            )

    def _validate_value_set(varname, var_type):

        if not hasattr(config, varname):
            raise ValueError(f"config.{varname} is not set")

        if not isinstance(getattr(config, varname), var_type):
            raise TypeError(f"config.{varname} is not of type {var_type}")

    ####################################################################################################

    # if not isinstance(config.COMPOSE_SUBFOLDERS, list):
    #     raise TypeError("config.COMPOSE_SUBFOLDERS must be of type list")

    _validate_path("PATH_FOLDER_BASE", enforce_in_base_path=False)
    _validate_path("PATH_FOLDER_GIT_BASE")
    _validate_path("PATH_FOLDER_RUNNING_STACK")
    _validate_path("PATH_FOLDER_GOOD_STACK")
    _validate_path("PATH_FILE_COMMIT_HASH")

    _validate_value_set("GIT_URL", str)
    _validate_value_set("GIT_USER", str)
    _validate_value_set("GIT_PASS", str)

    _validate_value_set("COMPOSE_SUBFOLDERS", (list, tuple, set))
    # config.COMPOSE_SUBFOLDERS = [config.FOLDER_GIT_BASE.joinpath(
    #     sub_folder) for sub_folder in config.COMPOSE_SUBFOLDERS]

    _validate_value_set("FEATURE__MARK_BAD_STACK", bool)
    _validate_value_set("FEATURE__DEV__WRITE_COMMIT_HASH", bool)
    _validate_value_set("FEATURE__DEV__DRY_RUN_CMDS", bool)

    # Validate logging config
    _validate_path("LOGGING_FILE_PATH", enforce_in_base_path=False)

    config.LOGGING_LEVEL = config.LOGGING_LEVEL.upper()
    if config.LOGGING_LEVEL not in logging.getLevelNamesMapping():
        raise ValueError(
            f"config.LOGGING_LEVEL must be one of {list(logging.getLevelNamesMapping().keys())}")


####################################################################################################
# run
####################################################################################################
def main():
    validate_config()
    setup_logger()

    changed_files = handler_git.load_git_repo()
    changed_stack_folders = handler_compose_stack.get_updated_stack_folders(
        changed_files)

    ####################################################################################################
    # ? create stack handler and load deploy info
    ####################################################################################################
    logger.info("Loading stack deploy settings...")

    changed_stacks: list[Stack_Handler] = []
    for folder in changed_stack_folders:
        stack_h = Stack_Handler(folder)
        settings = stack_h.get_deploy_settings(force_reload=True)

        changed_stacks.append(stack_h)

    changed_stacks = sorted(changed_stacks, key=lambda x: x.STACK_NAME)
    # changed_stacks = sorted(changed_stacks, key=lambda x: x.get_deploy_settings()["priority"])

    stack_handlers_untracked = _get_stacks_untracked()
    stack_handlers_to_remove: list[Stack_Handler] = _get_stacks_remove(
        changed_stacks)
    stack_handlers_to_deploy: list[Stack_Handler] = _get_stacks_deploy(
        changed_stacks)

    num_untracked_stacks = len(stack_handlers_untracked)
    if num_untracked_stacks != 0:
        logger.warning(
            f"{num_untracked_stacks} untracked Stack{'s' if num_untracked_stacks != 1 else ''} found in `{config.PATH_FOLDER_RUNNING_STACK}` ")

        _process_stack_queue(
            stack_handlers_untracked,
            action="removel (untracked)"
        )

    _process_stack_queue(stack_handlers_to_remove, action="removel")
    _process_stack_queue(stack_handlers_to_deploy, action="deployment")

    logger.info("Script is done")


def _get_stacks_untracked():
    stack_handlers_untracked: list[Stack_Handler] = []

    # find stacks in stack_running that don't exist in the git repo
    running_stack_folders = handler_compose_stack.get_stack_from_folder(
        search_folder=config.PATH_FOLDER_RUNNING_STACK,
        parent_path=config.PATH_FOLDER_RUNNING_STACK,
        make_path_relative=True
    )

    all_git_stack_folders = handler_compose_stack.get_all_git_stack_folders(
        True)

    for running_stack_path in running_stack_folders:
        print(running_stack_path)
        if running_stack_path not in all_git_stack_folders:
            print(f"removing untracked stack {running_stack_path}")
            running_stack_git_path = config.PATH_FOLDER_GIT_BASE.joinpath(
                running_stack_path)

            stack_h = Stack_Handler(running_stack_git_path)

            stack_handlers_untracked.append(stack_h)

    return stack_handlers_untracked


def _get_stacks_remove(changed_stacks: list[Stack_Handler]) -> list[Stack_Handler]:
    stack_handlers_to_remove = []
    for stack in changed_stacks:
        settings = stack.get_deploy_settings()

        if settings is None or settings["deploy"] is False:
            if stack.check_stack_running():
                stack_handlers_to_remove.append(stack)
            else:
                stack.logger.debug(
                    f"Stack is not set to deploy and is not currently running, skipping stack")

    return stack_handlers_to_remove


def _get_stacks_deploy(changed_stacks: list[Stack_Handler]) -> list[Stack_Handler]:
    stack_handlers_to_deploy = []
    for stack in changed_stacks:
        settings = stack.get_deploy_settings()

        if settings is not None and settings["deploy"] is True:
            stack_handlers_to_deploy.append(stack)

    return stack_handlers_to_deploy


def _process_stack_queue(stack_handlers: list[Stack_Handler], action: str):

    action = action.lower()
    if action not in ("deployment", "removel", "removel (untracked)"):
        raise ValueError(
            f"Invalid action '{action}', must be 'deployment' or 'removel'"
        )

    ####################################################################################################
    # Log queue
    ####################################################################################################
    num_stacks = len(stack_handlers)
    logger.info(
        f"{num_stacks} Stack{'s' if num_stacks != 1 else ''} queued for {action}:"
    )

    for stack_h in stack_handlers:
        logger.info(f"{' '*4} {stack_h.STACK_NAME}")

    ##################################################
    # handel queued stacks
    ##################################################
    for stack_h in stack_handlers:
        try:
            # deploy_success = stack_h.update_deployment()
            if action == "deployment":
                action_success = stack_h.deploy()
            elif action == "removel" or action == "removel (untracked)":
                action_success = stack_h.remove()
            else:
                raise ValueError(
                    f"Invalid action '{action}', must be 'deployment' or 'removel'"
                )

            if action_success:
                stack_h.logger.info(f"{action.capitalize()} successfull")
            else:
                stack_h.logger.critical(
                    f"{action.capitalize()} Failed due to unknown error"
                )

        except Exception as e:
            stack_h.logger.exception(f"Unhandelded error during {action}")
            stack_h.logger.critical(
                f"stack {action} failed due to unhandeld error"
            )


if __name__ == "__main__":
    main()
