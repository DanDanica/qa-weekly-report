"""Report sources.

To add a tool (Jira, Slack, TestRail, ...):
  1. Create sources/<name>.py with   collect(cfg, window, warn) -> {person_key: [Section, ...]}
  2. Add it to SOURCES below.
  3. Add its name to "sources" in config.json.
Nothing else changes: the report layout and the summary table pick it up.
"""
from . import ess, github

SOURCES = {
    "github": github.collect,
    "ess": ess.collect,
}
