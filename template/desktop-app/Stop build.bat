@echo off
rem The build ends within a minute and stays off until a start file is used again. The unfinished screen starts fresh then.
type nul > "%~dp0plan\runs\stop"
