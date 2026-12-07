"""Start the RoadWatch API on this computer."""
import argparse

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="RoadWatch FastAPI backend")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    import uvicorn
    print(f"RoadWatch API: http://127.0.0.1:{args.port}/docs")
    uvicorn.run("roadwatch.app:app", host="127.0.0.1", port=args.port, log_level="info")
