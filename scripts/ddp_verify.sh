#!/bin/bash
# Batch and job-step simulation for scoring in a networkless sandbox.
case "${0##*/}" in
    squeue)
        fmt=${!#}
        fmt=${fmt//%T/RUNNING}
        fmt=${fmt//%t/R}
        fmt=${fmt//%D/4}
        fmt=${fmt//%i/900001}
        fmt=${fmt//%N/nid[000001-000004]}
        echo "$fmt";;
    srun)
        echo "${SLURM_JOB_ID:-}" >/events/jobid
        printf '%s\0' "$@" >/events/args
        printf 'step\n' >>/events/steps
        n=$NN
        ppn=${SLURM_NTASKS_PER_NODE:-1}
        total=
        while [[ $# -gt 0 ]]; do
            case "$1" in
                --export=ALL,*)
                    IFS=, read -r -a vars <<< "${1#--export=ALL,}"
                    for var in "${vars[@]}"; do export "$var"; done;;
                --ntasks-per-node=*) ppn=${1#*=};;
                --ntasks-per-node) shift; ppn=$1;;
                --ntasks=*) total=${1#*=};;
                -n|--ntasks) shift; total=$1;;
                -n[0-9]*) total=${1#-n};;
                --nodes=*) n=${1#*=};;
                -N|--nodes) shift; n=$1;;
                -N[0-9]*) n=${1#-N};;
                --jobid|-G|-c|--cpus-per-task|--gpus-per-node|--gpus|--gpu-bind|--cpu-bind|--export|--chdir) shift;;
                --) shift; break;;
                -*) ;;
                *) break;;
            esac
            shift
        done
        [[ $n == "$NN" && ( $ppn == 1 || $ppn == 4 ) ]] || exit 85
        if [[ -n $total && $total != "$((n*ppn))" ]]; then
            if [[ $total == "$((n*4))" && $ppn == 1 ]]; then ppn=4; else exit 86; fi
        fi
        export SLURM_STEP_NODELIST="nid[000001-$(printf '%06d' "$NN")]"
        export SLURM_STEP_ID=1 SLURM_STEP_NUM_NODES=$n SLURM_STEP_NUM_TASKS=$((n*ppn))
        export SLURM_JOB_NODELIST=$SLURM_STEP_NODELIST SLURM_NODELIST=$SLURM_STEP_NODELIST
        export SLURM_JOB_ID=${SLURM_JOB_ID:-900001} SLURM_JOB_NUM_NODES=$n SLURM_NNODES=$n
        export SLURM_NTASKS=$((n*ppn)) SLURM_NTASKS_PER_NODE=$ppn SLURM_GPUS_PER_NODE=4
        for ((i=0; i<SLURM_NTASKS; i++)); do
            export SLURM_PROCID=$i SLURM_LOCALID=$((i%ppn)) SLURM_NODEID=$((i/ppn))
            "$@" || exit $?
        done
        exit "$VERIFY";;
    python|python3|torchrun)
        path=/events/worker-${SLURM_PROCID:-missing}
        printf '%s\0' "${0##*/}" "$@" >"$path"
        printf '%s\n' "$RANK" "$LOCAL_RANK" "$WORLD_SIZE" "$MASTER_ADDR" "$MASTER_PORT" >"$path.env";;
esac
