# BASH_ENV instala la instrumentación solo en la prueba de demo.sh.
audit_directory=$DEMO_TEST_AUDIT
audit_pythonpath=$PYTHONPATH

exec() {
    export DEMO_TEST_AUDIT="$audit_directory" DEMO_TEST_DIRECT=1
    export PYTHONPATH="$audit_pythonpath;$PYTHONPATH"
    builtin exec "$@"
}
