@echo off
rem Build tetris.bin from the DSL source.  Requires Python 3.10+ (py launcher).
cd /d "%~dp0"
py -3 tetris.py
if errorlevel 1 pause
