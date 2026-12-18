"""Prepare W13 anonymous relation packets after both rounds of fact reviews."""
from scripts import w12_relations
from scripts.w13_report import ARMS


def main(argv=None):
    w12_relations.main(argv, arms=ARMS, allow_empty=True)


if __name__ == "__main__":
    main()
