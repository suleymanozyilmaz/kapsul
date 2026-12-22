# kapsul

**Claude Code ajanlarını Evren LLM geçidi üzerinden, yalıtılmış bir sandıkta çalıştırın.**

[English](README.en.md) · [Güvenlik modeli](docs/guvenlik.md) · [Katkı](CONTRIBUTING.md)

kapsul, bir görevi (ör. "şu testi düzelt, commit at") Claude Code'a verir ve ajanı bir sandık içinde çalıştırır. Ajan yalnızca kendi git çalışma dizinine yazabilir. Ağda yalnızca Evren geçidine ulaşabilir. `.env`, `~/.ssh` gibi kimlik bilgilerini göremez. Her işin belirteç kullanımı günlük kotaya göre izlenir.

```text
kapsul run gorev.md
  ├─ yeni dal ve çalışma dizini:  ../projem.kapsul/<iş>  (kapsul/<iş>)
  ├─ sandık:  Docker/Podman konteyneri  ya da  macOS sandbox-exec
  │    ├─ ağ:     yalnızca süzgeçli vekil → Evren geçidi
  │    ├─ yazma:  yalnızca çalışma dizini + kendi dalı
  │    └─ gizli:  .env, secrets/, ~/.ssh, ~/.aws ... görünmez
  ├─ claude -p  (model: deepseek-v4.1-flash)
  └─ sonuç + kullanım kaydı + git bütünlük denetimi
```

## Neden?

Claude Code'un araç izin listesi tek başına güvenlik sınırı sayılmaz. İzinli komutlar (`make`, `npm run`, `go test`) projedeki kodu sizin yetkinizle çalıştırır. Bu yüzden bir istem enjeksiyonu `.env` dosyanızı okuyabilir, ağa çıkabilir ya da git kancası yerleştirebilir. kapsul sınırı işletim sistemi düzeyine taşır. Ayrıntılar [güvenlik modeli](docs/guvenlik.md) belgesinde.

## Kurulum

Gereksinimler: Python 3.11+, git ve aşağıdaki sandıklardan biri:

| Sistem | Sandık |
|---|---|
| Linux | Docker ya da Podman |
| Windows | Docker Desktop (WSL 2) ya da Podman Desktop |
| macOS | Docker Desktop / Podman, ya da ek kurulum gerektirmeyen yerleşik `sandbox-exec` |

```sh
pipx install kapsul        # ya da: uv tool install kapsul  /  pip install --user kapsul
kapsul init                # Evren belirtecinizi sorar, modeli listeden seçtirir
kapsul doctor              # her şey yerinde mi?
```

Konteyner imajı (`kapsul-agent`) ilk çalıştırmada yerelde kendiliğinden oluşturulur. İçinde Claude Code, git, python3 ve make bulunur. İsterseniz önceden `kapsul image build` ile de oluşturabilirsiniz. macOS `sandbox-exec` arka ucunu kullanacaksanız `claude` komutu makinenizde kurulu olmalıdır.

## Kullanım

Bir git deposunun içindeyken:

```sh
kapsul run gorev.md                          # görev dosyasıyla
kapsul run -m "parser_test.go'daki kırık testi düzelt ve commit at"
echo "README'yi güncelle" | kapsul run -
```

kapsul her iş için `kapsul/<iş-kimliği>` adında yeni bir dal açar ve bu dalı deponun yanındaki `<depo>.kapsul/<iş-kimliği>` dizinine çıkarır. Ana dizininize ve `main` dalınıza dokunmaz. İş bitince ajanın yaptıklarını inceleyip kendiniz birleştirirsiniz:

```sh
git log --oneline main..kapsul/20261222-101500
git diff main...kapsul/20261222-101500
git merge kapsul/20261222-101500             # beğendiyseniz
git worktree remove ../projem.kapsul/20261222-101500
```

Sık kullanılan seçenekler:

| Seçenek | Açıklama |
|---|---|
| `--id fix-42` | İş kimliği, aynı zamanda dal adı (`kapsul/fix-42`) |
| `--worktree YOL` | Var olan bir çalışma dizinini kullan. Korumalı dallarda (`main`, `master`, `dev`, `develop`) çalışmaz |
| `--base origin/dev` | Yeni dalın başlangıç noktası |
| `--max-turns 30` | Tur sınırı (varsayılan 60) |
| `--model AD` | Yalnızca bu iş için başka bir model. Kullanılabilir modelleri `kapsul models` listeler |
| `--profile go` | Araç profili. Verilmezse proje dosyalarından seçilir (go, node, python, rust, make) |
| `--backend docker` | `auto`, `docker`, `podman`, `macos` |

Kota ve kullanım:

```sh
kapsul usage
# Evren platform (live):
#   today 412,880 / 25,000,000 tokens (1.7%), 24,587,120 left; resets 2026-12-23 03:00 (local time)
```

## İş listesi: Evren'e devret, Claude'a kontrol ettir

Elinizde çok sayıda issue varsa, rutin işleri (hata düzeltmeleri, küçük özellikler) Evren'deki ucuz modellere devredebilirsiniz. Claude yalnızca sonucu kontrol eder ve böylece Claude belirteçlerinden tasarruf edersiniz.

```text
kapsul tasks github            # plan: öncelik (etiketten) + hangi model (kuraldan)
kapsul queue github            # devret → sandıkta test → başarısızsa çıktıyla tekrar → gerekirse üst model
kapsul review show gh-42       # Claude'un okuduğu kısa paket: görev, ajan raporu, test sonucu, diff
kapsul review approve gh-42    # dalı gönderir, taslak PR açar
kapsul review reject gh-42 -m "Boş liste durumunu da ele al"   # Evren'e bir tur daha
```

- **Kaynak:** `github` (bulunduğunuz deponun açık issue'ları), `github:sahip/depo` ya da yerel bir markdown dosyası veya dizini. Biçim için [examples/tasks.md](examples/tasks.md) dosyasına bakın.
- **Yönlendirme:** yapılandırmadaki `[[routes]]` kurallarıyla yapılır; issue etiketinin eşleştiği ilk kural geçerli olur. Örnek: `bug` → deepseek, `feature` → glm, `security`/`architecture` → `claude`. `claude`'a yönlendirilen işler devredilmez, onları Claude oturumda kendisi yapar.
- **Öncelik:** `p0` > `critical` > `p1` > `high` > `p2` > ... etiketlerinden okunur; işler bu sırayla ve en fazla 2'si aynı anda yürütülür.
- **Ön kontrol:** projenin testleri (`make test`, `go test ./...`, `npm test`, `cargo test` ya da `check_command`) **sandığın içinde** çalışır. Test geçmezse ajan, hata çıktısıyla aynı dalda bir tur daha dener. `escalate_model` verildiyse son tur o modelle yapılır.
- **Claude Code ile:** `kapsul skill install` komutu `/kapsul` becerisini kurar. Claude Code'da `/kapsul github` yazdığınızda Claude planı gösterir, onayınızı alır, kuyruğu çalıştırır, `claude`'a yönlendirilen işleri kendisi yapar ve sonuçları yalnızca inceleme paketlerinden kontrol eder. Taslak PR açmadan önce de sizden onay ister.

## Yapılandırma

`kapsul init` yapılandırma dosyasını oluşturur. Dosyanın yerini `kapsul doctor` gösterir: Linux ve macOS'ta `~/.config/kapsul/config.toml`, Windows'ta `%APPDATA%\kapsul\config.toml`. Bütün ayarlar [examples/config.toml](examples/config.toml) dosyasında açıklamalarıyla birlikte duruyor.

Belirteç bu dosyada tutulmaz. `kapsul init` onu yalnızca sizin okuyabildiğiniz ayrı bir `credentials` dosyasına yazar. Ortam değişkeni olarak da verebilirsiniz (CI için uygundur):

| Değişken | Anlamı |
|---|---|
| `EVREN_API_KEY` | Evren belirteci (eski adı `EVREN_API` de geçerli) |
| `EVREN_ENDPOINT` | Geçit ucu, `ana-makine:port` biçiminde. Varsayılanı `evren-llmapi.ssyz.org.tr:443` (eski adı `EVREN_UC` de geçerli) |
| `EVREN_MODEL`, `EVREN_DAILY_QUOTA`, `EVREN_QUOTA_THRESHOLD` | Model ve kota ayarlarını ezer |
| `KAPSUL_BACKEND`, `KAPSUL_IMAGE`, `KAPSUL_CA_FILE` | Sandık ayarlarını ezer |

**Kurumsal CA:** Geçidin TLS sertifikası kurumsal bir kök sertifika gerektiriyorsa `kapsul init --ca-file /yol/ca.pem` kullanın. Sandığa yalnızca bu tek dosya açılır.

**Ek araç zincirleri:** Temel imajda Go, Rust gibi araçlar yok. Gerekirse `FROM kapsul-agent:latest` ile kendi imajınızı oluşturun ([örnek](examples/Dockerfile.go)) ve `[run] image = "..."` ayarıyla onu seçin. Sandıkta ağ kapalı olduğundan bağımlılıklar önceden indirilmiş olmalı (ör. `vendor/` dizini ya da imaja eklenmiş paketler).

## Evren ile ilgili notlar

- Geçitte birden fazla model var. `kapsul models` hepsini listeler ve varsayılanı `*` ile işaretler. Varsayılan modeli `kapsul init` ile değiştirebilirsiniz. Başlangıçtaki varsayılan `deepseek-v4.1-flash`. Günlük belirteç limiti hesaba göre değişir ve zamanla değişebilir; kapsul bunu sabit bir sayı olarak tutmaz, platformun `/v1/quota` ucundan okur. `kapsul usage` günlük kullanım, kalan miktar, sıfırlanma saati, 5 dakikalık pencere, eşzamanlı istek sınırı ve kalan krediyi platformdan canlı gösterir. `kapsul init` limiti de oradan alır; platform yanıt vermezse sorar (`--daily-quota N` ile de verilebilir). `quota_threshold` ayarlıysa her iş başlamadan önce platformun sayacına bakılır.
- Hesap başına aynı modelde en fazla 2 eşzamanlı istek gözlendi. kapsul bu yüzden aynı anda en fazla 2 iş çalıştırır (`max_concurrent`).
- Yerel kayıt yaklaşık bir değerdir; esas sayaç geçidin kendisidir. `quota_threshold = 0.9` verirseniz kota %90'a ulaşınca yeni iş başlamaz.
- İstemler ve yanıtlar geçitte işlenir. Geçidin içerik süzgeci güvenlikle ilgili istemleri reddedebilir. Maskelenmemiş hassas veriyi görev metnine koymayın.

## Çıkış kodları

| Kod | Anlamı |
|---|---|
| 0 | Başarılı |
| 1 | Ajan hata ile bitti ya da sonuç alınamadı |
| 2 | Kullanım ya da yapılandırma hatası |
| 3 | Kota eşiği aşıldı ya da eşzamanlı iş sınırı dolu |
| 5 | **Güvenlik uyarısı:** git kancaları ya da yapılandırması değişti, ya da başka bir dal taşındı. Ayrıntıyı okumadan o dizinde git çalıştırmayın |
| 130/143 | Ctrl-C / SIGTERM ile durduruldu |

## Geliştirme

```sh
git clone https://github.com/suleymanozyilmaz/kapsul && cd kapsul
pip install -e .
python -m unittest discover -s tests -t tests
```

Konteyner testleri çalışan bir Docker ya da Podman gerektirir, macOS sandık testleri de macOS gerektirir. Bunlar yoksa testler atlanır. Ayrıntılar [CONTRIBUTING.md](CONTRIBUTING.md) dosyasında.

## Lisans

[MIT](LICENSE)
