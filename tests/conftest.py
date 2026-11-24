import os

# The suite's own runs are not simulation anyone asked for, so they stay out of the run ledger.
os.environ["TIMSIM_RUN_LOG"] = "off"
