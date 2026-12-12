# -*- coding: utf-8 -*-
"""允許以 ``python -m tricore`` 直接啟動 HTTP 服務。"""
from .server import main

if __name__ == "__main__":
    raise SystemExit(main())
