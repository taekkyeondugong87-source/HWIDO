"""HWIDO GUI/OS를 자식 프로세스에서만 실행 (런처 감시·크래시 재시작용)."""
import os
import sys

if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    import hwido_main  # noqa: E402

    hwido_main.start_os()
