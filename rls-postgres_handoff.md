docker run --detach --rm --name gym-tracker-redis-check -p 6380:6379 redis:7-alpine
export REDIS_TEST_URL='redis://127.0.0.1:6380/15'
a1aafce20a9cc64f0d3311d97f5c51ca64df3511a7cfe5ec11c753b79292e840

ivanw@Ivan_Acer MINGW64 ~/Desktop/UNSW COMPSCI/Final-Rep (Ivan-Wong-SWE/Security)
$ uv run --extra test pytest
warning: `--extra test` has no effect when used outside of a project
================================================= test session starts ==================================================
platform win32 -- Python 3.11.16, pytest-9.1.1, pluggy-1.6.0
rootdir: C:\Users\ivanw\Desktop\UNSW COMPSCI\Final-Rep
collected 0 items / 1 error                                                                                             

======================================================== ERRORS ========================================================
___________________________________ ERROR collecting backend/tests/test_security.py ____________________________________
ImportError while importing test module 'C:\Users\ivanw\Desktop\UNSW COMPSCI\Final-Rep\backend\tests\test_security.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
..\..\..\AppData\Roaming\uv\python\cpython-3.11-windows-x86_64-none\Lib\importlib\__init__.py:126: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
backend\tests\test_security.py:10: in <module>
    import jwt
E   ModuleNotFoundError: No module named 'jwt'
=============================================== short test summary info ================================================
ERROR backend/tests/test_security.py
!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
=================================================== 1 error in 0.30s ==========