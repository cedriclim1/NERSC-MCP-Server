#!/bin/sh
discovery() {
    cat <<'EOF'
Use nersc directly. Load only needed schemas once. Batch deferred ToolSearch. Use job_status(jobid) for one job, job_postmortem(jobid) for failure, nersc_status() for lists, check_storage() for quotas, get_job_context(script_path) for accounts, queue_advise for QOS and queue_wait_stats for waits. Stop when answered.
EOF
}

codex_reads() {
    cat <<'EOF'
In Codex, use ONE exec for read-only lookups. In that first exec, resolve the needed NERSC names from ALL_TOOLS and immediately await tools[name](args). Batch independent reads. Return relevant fields and warnings, skipping a separate catalog printout. Pause if a tool or argument is unclear.
EOF
}

if [ "${1:-}" = "--codex-discovery" ]; then
    discovery
    codex_reads
    exit 0
fi

if [ "${1:-}" = "--discovery" ]; then
    discovery
    exit 0
fi

emit_text() {
    discovery
    if [ "${1:-}" = "--codex" ]; then
        codex_reads
        cat <<'EOF'
On Perlmutter use the nersc skill and verify MCP tools in the host catalog.
For storage, quotas, disk usage, placement or moves call check_storage FIRST. Never compute or run du/df/find scans on a login node. Size large trees on xfer.
EOF
    else
        cat <<'EOF'
On NERSC Perlmutter, use the nersc skill and verify MCP tool availability in the host catalog.
For ANY storage, quota, disk-usage, data-placement, or data-movement question ($SCRATCH vs CFS vs $HOME, migrating projects, I/O problems), call check_storage FIRST.
check_storage reports quotas, placement advice, and purge policy.
Never run raw du/df/find scans on a login node.
Sizing a large tree is an xfer-queue job.
For running, submitting, monitoring, or debugging SLURM jobs, load the /nersc skill and follow its workflow.
EOF
    fi
    cat <<'EOF'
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

emit_text "${1:-}"
