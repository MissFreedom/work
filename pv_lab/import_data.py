"""离线导入，不要求服务器运行。"""
import argparse,json
from contextlib import closing
from pathlib import Path
from backend.storage import connect,init_db
from backend.import_api import parse_file,FormatError,MAX_BYTES
from backend.ingest import ingest,ImportProblem

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('file',type=Path)
    parser.add_argument('--db',type=Path,default=Path(__file__).parent/'data/lab.sqlite3')
    parser.add_argument('--dry-run',action='store_true')
    args=parser.parse_args()
    try:
        with args.file.open('rb') as file:
            payload=parse_file(file.read(MAX_BYTES+1),args.file.suffix.lower()=='.csv')
        args.db.parent.mkdir(parents=True,exist_ok=True)
        with closing(connect(str(args.db))) as db:
            init_db(db)
            print(json.dumps(ingest(db,payload,dry_run=args.dry_run),ensure_ascii=False))
    except (ImportProblem,FormatError) as exc:
        print(json.dumps({'errors':exc.errors},ensure_ascii=False,indent=2))
        raise SystemExit(1)

if __name__=='__main__':
    main()
