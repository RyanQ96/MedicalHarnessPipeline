"""Prepare anonymous W14 relation packets once both fact reviews are complete."""
from scripts import w12_relations
from scripts.w14_run import ARMS


def main(argv=None):
    w12_relations.main(argv, arms=ARMS, allow_empty=True)


if __name__ == "__main__":
    main()
