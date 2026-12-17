#!/bin/sh
cat <<'EOF'
On NERSC Perlmutter, use the nersc skill and verify MCP tool availability in the host catalog.
For ANY storage, quota, disk-usage, data-placement, or data-movement question ($SCRATCH vs CFS vs $HOME, migrating projects, I/O problems), call check_storage FIRST.
check_storage reports quotas, placement advice, and purge policy.
Never run raw du/df/find scans on a login node.
Sizing a large tree is an xfer-queue job.
For running, submitting, monitoring, or debugging SLURM jobs, load the /nersc skill and follow its workflow.
For new jobs use queue_advise, queue_wait_stats and submit_job dry-run. Reuse your approved interactive allocation via srun --jobid for subsequent steps. Use job_postmortem for failures.
No compute on login nodes.
EOF
