import subprocess

def main():
    for args in (["status", "--short"], ["diff", "--stat"], ["diff", "--cached", "--stat"], ["log", "-5", "--oneline"]):
        print("\n$ git", *args, flush=True)
        subprocess.run(["git", *args], check=False)

if __name__ == "__main__":
    main()
