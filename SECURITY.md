# Security policy / Güvenlik politikası

kapsul is a sandbox: a way for the agent to read a secret, reach the network beyond the Evren gateway, write
outside its worktree, or leave code that later runs outside the sandbox is a vulnerability.

**Please do not open a public issue for a vulnerability.** Report it privately through GitHub's
"Report a vulnerability" button (Security → Advisories) on this repository. Include the backend (docker, podman,
macos), OS and version, kapsul version and a minimal reproduction. You should get an answer within 7 days.

---

kapsul, ajanı yalıtılmış bir ortamda (sandbox) çalıştırır. Ajanın gizli bir bilgiyi okuyabildiği, Evren geçidi dışında ağa çıkabildiği, çalışma dizini
dışına yazabildiği ya da yalıtılmış ortamın dışında sonradan çalışacak kod bırakabildiği her yol bir güvenlik açığıdır.

**Lütfen güvenlik açıkları için herkese açık bir issue açmayın.** Bu depodaki GitHub "Report a vulnerability"
düğmesiyle (Security → Advisories) gizli olarak bildirin. Arka ucu (docker, podman, macos), işletim sistemi ve
sürümünü, kapsul sürümünü ve en küçük yeniden üretim adımlarını ekleyin. 7 gün içinde yanıt almanız gerekir.

The threat model and known limits: [docs/security.md](docs/security.md) · [docs/guvenlik.md](docs/guvenlik.md)
