import uvicorn

UVICORN_WORKING_DIR = '/home/user/GPCS-API/src'
UVICORN_PYTHON_MODULE = 'main:app'
UVICORN_BIND_HOST = '127.0.0.1'
UVICORN_BIND_PORT = 9000
UVICORN_WORKER_NUM = 1

if __name__ == '__main__':
    uvicorn.run(UVICORN_PYTHON_MODULE, app_dir = UVICORN_WORKING_DIR, 
                host = UVICORN_BIND_HOST, port = UVICORN_BIND_PORT, 
                workers = UVICORN_WORKER_NUM)
