****** THIS IS A PLACEHOLDER FILE ******

## This directory is the default path for GPCS databases.

Normally, the databases are empty since this repository is dedicated to 
sharing Python code rather than experimental data.

## To obtain database files for practical uses...

1. Fetching precompiled databases from other sources;

2. Put the database files ("experiment", "part", etc.)
under the [default](./default) directory;

Alternatively, if you have already obtained the databases but wish to keep 
them outside this directory:

3. Configuring GPCS-API to use databases located elsewhere, by changing 
the value of ```LOCAL_RESOURCE_ROOT``` in ```setting.py``` to your desired 
path; this path should point to a writable directory and should contain at 
least one subdirectory named "default", in which GPCS database files 
("experiment", "part", etc.) reside.
