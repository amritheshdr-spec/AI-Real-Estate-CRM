from pathlib import Path
from secrets import token_urlsafe
import os
ROOT = Path(__file__).resolve().parent
DATA = Path(os.getenv("CRM_DATA") or ROOT / "data").resolve()
KEY = DATA / "access.key"
DB = DATA / "crm.db"
def prepare():
 DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
 if not KEY.exists():
   with KEY.open("x", encoding="ascii") as f:
    f.write(token_urlsafe(32))
 KEY.chmod(0o600)
 print("Storage ready:", DATA)
if __name__ == "__main__":
 prepare()
