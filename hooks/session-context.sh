#!/bin/sh
discovery() {
    cat <<'EOF'
Use nersc directly. Load only needed schemas once. Batch deferred ToolSearch. Use job_status(jobid) for one job, job_postmortem(jobid) for failure, nersc_status() for lists, check_storage() for quotas, get_job_context(script_path) for accounts, queue_advise for QOS and queue_wait_stats for waits. Stop when answered.
EOF
}

if [ "${1:-}" = "--discovery" ]; then
    discovery
    exit 0
fi

emit_text() {
    discovery
    cat <<'EOF'
On NERSC Perlmutter, use the nersc skill and verify MCP tool availability in the host catalog.
For ANY storage, quota, disk-usage, data-placement, or data-movement question ($SCRATCH vs CFS vs $HOME, migrating projects, I/O problems), call check_storage FIRST.
check_storage reports quotas, placement advice, and purge policy.
Never run raw du/df/find scans on a login node.
Sizing a large tree is an xfer-queue job.
For running, submitting, monitoring, or debugging SLURM jobs, load the /nersc skill and follow its workflow.
Reuse an owned allocation via srun --jobid throughout the task, including one-node analysis. For new work use queue_advise with task, queue_wait_stats and submit_job dry-run. If advised to wait, defer allocation until estimated_start and refresh the preview then. Use job_postmortem for failures.
No compute on login nodes.
EOF
}

if [ "${1:-}" = "--antigravity" ]; then
    [ -t 0 ] || cat >/dev/null
    printf '{"injectSteps":[{"systemMessage":{"systemMessage":"'
    emit_text | awk '
        {
            gsub(/\\/, "\\\\")
            gsub(/"/, "\\\"")
            if (NR > 1) printf "\\n"
            printf "%s", $0
        }
    '
    printf '"}}]}\n'
    exit 0
fi

emit_text
