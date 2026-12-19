#!/bin/sh
discovery() {
    cat <<'EOF'
Use nersc directly. Batch deferred ToolSearch. Use job_status(jobid) for one job, job_postmortem(jobid) for failures, get_job_context(script_path) for accounts. Stop when answered.
EOF
}

codex_reads() {
    cat <<'EOF'
In Codex resolve ALL_TOOLS names and await tools[name](args) in the same exec. Batch independent calls. Pass jobid as a string. Allow authorized reads and retries.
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

case "${1:-}" in
    --codex-full)
        skill_dir=$(CDPATH='' cd -P "$(dirname "$0")/../skills/nersc" && pwd) || exit 1
        [ -r "$skill_dir/SKILL.md" ] || exit 1
        emit_text --codex
        printf 'The nersc skill follows. Resolve its links under %s.\n' "$skill_dir"
        cat "$skill_dir/SKILL.md"
        ;;
    --claude)
        discovery
        cat <<'EOF'
Use visible tools directly for reads, including wait and cost estimates. For regular costs use queue_advise(task="production") with total GPUs. Check privacy. For quotas or placement call check_storage first. No raw scheduler fallback, login node compute or du/df/find scans.
Before planning a run, running, releasing or diagnosing GPU congestion, read the nersc skill and references/jobs.md. Stop if unavailable. Reuse owned jobs via srun --jobid. Require dry-run and approval for batch.
EOF
        ;;
    *) emit_text "${1:-}" ;;
esac
