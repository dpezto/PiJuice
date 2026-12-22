/*
   Template for a setuid program that calls a script.

   The script must not be setuid, that's what this program is for.

   This is a template program.  You need to fill in the name of the
   script that must be executed.  This is done by changing the
   definition of FULL_PATH below.

   There are also some rules that should be adhered to when writing
   the script itself.

   The first and most important rule is to never, ever trust that the
   user of the program will behave properly.  Program defensively.
   Check your arguments for reasonableness.  If the user is allowed to
   create files, check the names of the files.  If the program depends
   on argv[0] for the action it should perform, check it.

   The script should then set the variable IFS to the string
   consisting of <space>, <tab>, and <newline>.  After this (*not*
   before!), the PATH variable should be set to a reasonable value and
   exported.  Do not expect the PATH to have a reasonable value, so do
   not trust the old value of PATH.  You should then set the umask of
   the program by calling umask 077 # or 022 if you want the files to
   be readable
   If you plan to change directories, you should either unset CDPATH
   or set it to a good value.  Setting CDPATH to just ``.'' (dot) is a
   good idea.
*/

#include <unistd.h>
#include <stdlib.h>
#include <stdio.h>
#include <sys/types.h>
#include <pwd.h>
#include <sys/stat.h>
#include <string.h>
#include <grp.h>

/* CONFIGURATION SECTION */

#ifndef FULL_PATH       /* so that this can be specified from the Makefile */
#define FULL_PATH       "/usr/bin/pijuice_cli.py"
//#error "You must define FULL_PATH somewhere"
#endif
#ifndef UMASK
#define UMASK           077
#endif

/* END OF CONFIGURATION SECTION */

/*
   The caller chooses the environment, and after setreuid() below the kernel no
   longer marks the new process as privileged, so neither Python nor glibc would
   distrust it. HOME alone was enough to run any code as pijuice (Python imports
   usercustomize from ~/.local), and LOCPATH/GCONV_PATH load files for glibc.
   Pass on only what the terminal menu needs; everything else is dropped.
*/
static const char *const keep[] = {"TERM=", "COLORTERM=", "NO_COLOR=", "LANG=", "LC_"};
#define MAX_ENV 24

/* pckg-pijuice.sh looks for this text: it refuses to ship an older binary. */
static const char revision[] __attribute__((used)) = "pijuice-wrapper-rev-2";

static int
kept(const char *var)
{
    for (size_t i = 0; i < sizeof keep / sizeof *keep; i++)
        if (strncmp(var, keep[i], strlen(keep[i])) == 0)
            return 1;
    return 0;
}

int
main(int argc, char **argv)
{
    struct stat statb;
    struct passwd *result;
    char *effective_user;
    gid_t i2cgid;
    struct group *grp;
    gid_t rootlist[] = {0, 0};

    gid_t egid = getegid();
    uid_t euid = geteuid();

    result = getpwuid(euid);
    effective_user = result ? result->pw_name : "its setuid owner";

    /* Get gid of i2c group */
    if ((grp = getgrnam("i2c")) == NULL ){
      perror("getgrnam() error");
      exit(1);
    } else {
      i2cgid = grp->gr_gid;
    }

    /* Add i2c group to roots supplementary groups */
    if (getuid() == 0) {
      /* Effective uid has to be root to use setgroups */
      seteuid(0);
      rootlist[1] = i2cgid;
      if (setgroups(2, rootlist) != 0) {
        perror("setgroups() error");
        exit(1);
      }
      seteuid(euid);
    }

    /*
       Sanity check #1.
       This check should be made compile-time, but that's not possible.
       If you're sure that you specified a full path name for FULL_PATH,
       you can omit this check.
    */
    if (FULL_PATH[0] != '/') {
        fprintf(stderr, "%s: %s is not a full path name\n", argv[0],
            FULL_PATH);
        fprintf(stderr, "You can only use this wrapper if you\n");
        fprintf(stderr, "compile it with an absolute path.\n");
        exit(1);
    }

    /*
       Sanity check #2.
       Check that the owner of the script is equal to either the
       effective uid or the super user.
    */
    if (stat(FULL_PATH, &statb) < 0) {
        perror("stat");
        exit(1);
    }
    if (statb.st_uid != euid) {
        fprintf(stderr, "%s: %s has the wrong owner\n", argv[0],
            FULL_PATH);
        fprintf(stderr, "The script should be owned by %s.\n", effective_user);
        exit(1);
    }

    /* Never run the script with half-changed ids. */
    if (setregid(egid, egid) < 0 || setreuid(euid, euid) < 0) {
        perror("setregid/setreuid");
        exit(1);
    }

    extern char **environ;
    char *newenv[MAX_ENV + 2];
    int n = 0;
    newenv[n++] = "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin";
    for (char **p = environ; *p && n <= MAX_ENV; p++)
        if (kept(*p))
            newenv[n++] = *p;
    newenv[n] = NULL;

    umask(UMASK);

    /* -I: no PYTHON* variables, no user site-packages, no script folder in sys.path. */
    char *newargs[argc + 3];
    n = 0;
    newargs[n++] = "python3";
    newargs[n++] = "-I";
    newargs[n++] = FULL_PATH;
    for (int i = 1; i < argc; i++)
        newargs[n++] = argv[i];
    newargs[n] = NULL;
    execve("/usr/bin/python3", newargs, newenv);
    perror("execve /usr/bin/python3");
    exit(1);
}
