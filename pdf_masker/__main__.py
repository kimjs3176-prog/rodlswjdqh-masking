# SPDX-License-Identifier: AGPL-3.0-or-later
import sys

from .cli import main

if __name__ == "__main__":   # 여러 프로세스로 처리할 때 하위 프로세스가 다시 실행하지 않도록
    sys.exit(main())
