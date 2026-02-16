# ToDo

- [x] Implement startup priority property for services
- [x] Implement healthcheck timeout into deploy.yml file
- [ ] load git password/token from secrets file?
- [x] check "stack_running" directory for old files/folders (it can sometimes happen that old stack folders are left without removing)
    This could happen when the git repo and the "last_commit" folders/file get removed and the script is rerun
    or more likely when a stack is completly removed from the repo.
    Not totally sure, only happend once.
    possible solution:
        - check "stack_running" directory for all running stacks
        - compare that to the stacks found in the git repo
        - if they are not found in git, remove them
    this requires a bit of a resdtructure how I check for stacks and run the deploy sequence
- [x] find a way to run git pull in a way where it overwrites local changes
    this can happen when files are manually change in the git repo for testing,
    when you then run the script it fails because the local git repo has uncommited changes

