"""
Fail if a dependency has a known vulnerability that a newer version fixes.

Usage: pip-audit --format json ... > report.json; python audit.py report.json

The log of this job is public. Advisories without a fixed version are therefore left out. Maintainers see
them when they run pip-audit on their own machine, as described in CONTRIBUTING.md.
"""

import json
import sys


def main(path):
    # A missing or broken report raises an error here, so a crashed audit does not look like a clean one.
    with open(path) as file:
        dependencies = json.load(file)['dependencies']
    skipped = [item['name'] for item in dependencies if 'skip_reason' in item]
    if skipped or not dependencies:
        sys.exit(f'These packages could not be checked: {", ".join(skipped) or "all"}')

    found = [
        f'{item["name"]} {item["version"]}: {advisory["id"]}, fixed in {", ".join(advisory["fix_versions"])}'
        for item in dependencies
        for advisory in item['vulns']
        if advisory['fix_versions']
    ]
    print('\n'.join(found) or f'{len(dependencies)} packages checked, no update needed.')
    return bool(found)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1]))
