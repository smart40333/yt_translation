import uvicorn

if __name__ == "__main__":
    uvicorn.run("yt_zhsub_server.main:app", host="127.0.0.1", port=8766, reload=False)
