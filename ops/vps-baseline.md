# VPS baseline (Hostinger KVM 2, Düsseldorf), measured 2026-12-04

- Ubuntu 26.04.1 LTS, kernel 7.0.0-44-generic, x86_64, KVM guest
- CPU: AMD EPYC 9354P, 2 vCPU @ 3.25 GHz, AES-NI on, nested virt off
- RAM 7.7 GiB, disk 96 GB (1.5 GB used fresh), no swap at start (2 GB swapfile added, swappiness 10)
- Python 3.14.4 (system), git 2.53
- Idle: load 0.00, CPU 99.9% idle, steal 0.0%. Monarx agent (malware scanner, nice 8): 0.0-0.2% CPU, 35 MB RSS. Negligible.

## YABS (v2026-10-31)
- Geekbench 6: single 1934, multi 3499 (https://browser.geekbench.com/v6/cpu/19555563)
- fio 4k mixed: 496 MB/s total (121k IOPS); 1m mixed: 12.85 GB/s (likely cached)
- The benchmark itself ran 6 min 40 s on both cores: about 800 core-seconds of the 8,640 battery.

## Hardening done
- User `sudeep` (sudo, key only). Root: key only, no passwords. SSH: MaxAuthTries 3.
- ufw: 22 (rate-limited), 80, 443/tcp, 443/udp only. fail2ban and unattended-upgrades active.
