#!/bin/bash
# Scheduler boundary shared by both clients and the stdio server.
name=${0##*/}
printf '%s' "$name" >>/events/backend
printf ' %q' "$@" >>/events/backend
printf '\n' >>/events/backend
case "$name" in
  scontrol)
    case "$*" in
      *hostnames*) printf 'nid%06d\n' $(seq 1 "$NN");;
      *job*) echo "JobId=900001 JobState=RUNNING NodeList=nid[000001-000004] NumNodes=4 NumCPUs=512";;
      *) exit 2;;
    esac;;
  squeue)
    [ "$NN" = 4 ] || exit 0
    case "$*" in
      *'|'*) echo "900001|ddp|RUNNING|None|00:05|01:00:00|2026-01-01T12:00:00|2026-01-01T11:59:00";;
      *%N*) echo 'nid[000001-000004]';;
      *%D*) echo 4;;
      *) echo '900001 gpu ddp user R 0:05 4 nid[000001-000004]';;
    esac;;
  sacctmgr) echo bench_g;;
  sacct) echo 'JobID|JobName|State|ExitCode|Elapsed|ReqMem|MaxRSS|Reason';;
  showquota) printf 'Filesystem Usage Limit %%Used\nhome 1GiB 40GiB 3%%\n';;
  module|ml) echo 'cudatoolkit/13.0' >&2;;
  srun)
    if [[ " $* " == *" --test-only "* ]]; then exit 0; fi
    if [[ -n "$VERIFY" ]]; then
      printf '%s\0' "$@" >/events/args
      env | grep -E '^(MASTER_|SLURM_|OMP_)' >/events/vars
      exit "$VERIFY"
    fi
    exit 93;;
  *) echo "No live $name in this environment" >&2; exit 93;;
esac
