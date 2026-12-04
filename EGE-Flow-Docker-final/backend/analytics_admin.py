"""Local operator commands; no administration endpoint is exposed over HTTP."""
import argparse
import os
from .db import Base, engine, Session, AnalyticsSetting
from .analytics import initialize, setting


def main():
    parser=argparse.ArgumentParser(description='GIAC local administration')
    parser.add_argument('command',choices=['show-token','rotate-token'])
    args=parser.parse_args()
    Base.metadata.create_all(engine)
    with Session() as db:
        initialize(db)
        if args.command=='rotate-token':
            if os.getenv('ANALYTICS_TOKEN'):
                parser.error('Token is set by ANALYTICS_TOKEN; change that environment variable instead')
            import secrets
            db.get(AnalyticsSetting,'access-token').value=secrets.token_hex(32)
        token=os.getenv('ANALYTICS_TOKEN') or setting(db,'access-token')
        db.commit()
        print(token)


if __name__=='__main__':
    main()
