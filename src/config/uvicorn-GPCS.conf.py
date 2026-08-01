import uvicorn

UVICORN_WORKING_DIR = '/home/user/GPCS-API/src'
UVICORN_PYTHON_MODULE = 'main:app'
UVICORN_BIND_HOST = '127.0.0.1'
UVICORN_BIND_PORT = 9000
UVICORN_WORKER_NUM = 1

UVICORN_LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "default": {
            "()": "uvicorn.logging.DefaultFormatter",
            "fmt": "%(asctime)s - %(levelprefix)s %(message)s",
            "datefmt": "%Y-%m-%d %H:%M:%S",
            "use_colors": False
        },
        "access": {
            "()": "uvicorn.logging.AccessFormatter",
            "fmt": '%(asctime)s - %(levelprefix)s %(client_addr)s - "%(request_line)s" %(status_code)s',
            "datefmt": "%Y-%m-%d %H:%M:%S",
            "use_colors": False
        },
    },
    "handlers": {
        "default": {
            "formatter": "default",
            "class": "logging.FileHandler",
            "filename": "GPCS_error.log",
        },
        "access": {
            "formatter": "access",
            "class": "logging.FileHandler",
            "filename": "GPCS_access.log",
        },
    },
    "loggers": {
        "uvicorn": {"handlers": ["default"], "level": "INFO", "propagate": False},
        "uvicorn.error": {"level": "INFO"},
        "uvicorn.access": {"handlers": ["access"], "level": "INFO", "propagate": False},
    },
}

if __name__ == '__main__':
    uvicorn.run(UVICORN_PYTHON_MODULE, app_dir = UVICORN_WORKING_DIR, 
                host = UVICORN_BIND_HOST, port = UVICORN_BIND_PORT, 
                workers = UVICORN_WORKER_NUM, log_config = UVICORN_LOGGING)
