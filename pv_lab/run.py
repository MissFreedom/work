"""光伏优化实验分析工作台启动入口。"""
import argparse
from pathlib import Path
import uvicorn
from backend.app import create_app

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='光伏优化实验分析工作台')
    parser.add_argument('--db', type=Path, default=Path(__file__).parent/'data'/'lab.sqlite3')
    parser.add_argument('--demo', action='store_true', help='生成隔离的模拟数据（只需一次）')
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--host', default='127.0.0.1')
    args = parser.parse_args()
    uvicorn.run(create_app(args.db, args.demo), host=args.host, port=args.port)
