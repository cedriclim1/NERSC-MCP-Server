#!/bin/sh
discovery() {
    cat <<'EOF'
Call visible NERSC tools directly. Batch deferred ToolSearch. Use job_status(jobid) for one job, job_postmortem(jobid) for failures, get_job_context(script_path) for accounts. Stop when answered.
EOF
}

codex_reads() {
    cat <<'EOF'
Resolve ALL_TOOLS names and await tools[name](args) in the same exec. Batch independent calls. Pass jobid as a string. Allow authorized reads and retries.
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
    fi
    cat <<'EOF'
Use the nersc skill on Perlmutter. For storage or quotas call check_storage first. No login node compute or du/df/find scans. Size large trees on xfer.
Reuse owned jobs via srun --jobid. Before new work follow the skill's queue and dry-run checks.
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
