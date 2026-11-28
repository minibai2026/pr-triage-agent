"""Allow `python3 -m pr_triage ...` from the src/ directory."""
from pr_triage.agent import main

if __name__ == "__main__":
    raise SystemExit(main())
