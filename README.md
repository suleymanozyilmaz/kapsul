<p align="center">
  <img src="docs/assets/hero.svg" width="880" alt="kapsul: Planlama ve inceleme ana modelde, rutin kodlama yardımcı modellerde. Hepsi yalıtılmış bir ortamda.">
</p>

<p align="center">
  <a href="https://github.com/suleymanozyilmaz/kapsul/actions/workflows/ci.yml"><img src="https://github.com/suleymanozyilmaz/kapsul/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/platform-Linux%20%C2%B7%20macOS%20%C2%B7%20Windows-6E56CF" alt="Linux · macOS · Windows">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-D97757" alt="MIT"></a>
</p>

<p align="center"><a href="README.en.md">English</a> · <a href="docs/guvenlik.md">Güvenlik modeli</a> · <a href="CONTRIBUTING.md">Katkı</a></p>

> **Resmî değildir.** kapsul bağımsız bir açık kaynak projesidir; Evren Platformu'yla ya da onu işletenlerle bir bağlantısı yoktur. **Kendi Evren LLM API anahtarınızla** çalışır; bütün kullanım sizin hesabınıza ve platformun kullanım koşullarına tabidir.

## Ne işe yarar?

Claude Code ile çalışırken belirteçlerin çoğu rutin işlere gider: küçük hata düzeltmeleri, basit özellikler, test güncellemeleri. kapsul bu işleri [Evren LLM geçidindeki](https://evren.ssyz.org.tr) modellere (ör. `deepseek-v4.1-flash`) devreder. Planlama, zor işler ve sonuçların kısa bir paketten incelenmesi ana modelde (bugün Claude) kalır.

<p align="center">
  <img src="docs/assets/flow.svg" width="900" alt="Akış: 1) Ana model (bugün Claude Code) 50 issue'yu okuyup planlar. 2) Onayınızla işleri etiket kurallarına göre (bug → deepseek, feature → glm) Evren modellerine dağıtır; modeller işi yalıtılmış ortamda yapar ve test eder. 3) Ana model inceleme paketini (görev, ajan raporu, test sonucu, diff) inceler; beğenmediği işi geri bildirimle bir tur daha yaptırır. 4) Onayınızla taslak PR açar. security/architecture işleri ana modelde kalır.">
</p>

Bu sırada ajan, bilgisayarınızın geri kalanından ayrılmış **yalıtılmış bir ortamda (sandbox)** çalışır: projenin ona ayrılan kopyasında kod yazar ve test eder, ama şifrelerinize ve internetin geri kalanına ulaşamaz.

İki şekilde kullanılır:
- **İş listesi kipi:** GitHub issue'larını ya da bir markdown dosyasındaki görevleri dağıtır, test eder ve incelemeye hazırlar. Claude Code'daki `/kapsul` becerisiyle bütün süreç tek bir oturumdan yürütülür.
- **Tek iş:** `kapsul run -m "şu testi düzelt"` komutu tek bir görevi bir Evren modeliyle yalıtılmış ortamda çalıştırır.

## Yalıtılmış ortam (sandbox) nedir?

Kodu yazan yapay zekâ ajanını, bilgisayarınızda çalışan bir misafir gibi düşünün. kapsul ona evin anahtarını vermez; içinde yalnızca işine yarayan şeylerin olduğu kapalı bir oda verir. Teknik olarak bu oda bir Docker/Podman konteyneri ya da macOS'un yerleşik `sandbox-exec` korumasıdır.

| Ajan şunları yapabilir | Ajan şunları yapamaz |
|---|---|
| Projenin kendisine ayrılan kopyasında dosya okuyup yazmak | Ana proje dizininize ya da diğer dosyalarınıza yazmak |
| Testleri çalıştırmak, kendi dalına commit atmak | Git kancası yerleştirip sonradan sizin yetkinizle kod çalıştırmak |
| Evren geçidindeki modelle konuşmak | İnternette başka bir adrese ulaşmak |
| | `.env`, `~/.ssh`, `~/.aws` gibi gizli bilgileri okumak |

**Neden gerekli?** Claude Code'un araç izin listesi tek başına güvenlik sınırı sayılmaz. İzinli komutlar (`make`, `npm run`, `go test`) projedeki kodu sizin yetkinizle çalıştırır. Bir issue'ya ya da dosyaya gizlenmiş kötü niyetli bir talimat (istem enjeksiyonu) bu yolla `.env` dosyanızı okuyabilir ya da ağa çıkabilir. Kodu başka bir model yazdığında bu risk daha da büyür. kapsul sınırı işletim sistemi düzeyine taşır ve ajanın yazdığı kodu bu ortamın dışında hiçbir zaman çalıştırmaz. Ayrıntılar ve bilinen sınırlar [güvenlik modeli](docs/guvenlik.md) belgesinde.

```text
kapsul run gorev.md
  ├─ yeni dal ve çalışma dizini:  ../projem.kapsul/<iş>  (kapsul/<iş>)
  ├─ yalıtılmış ortam:  Docker/Podman konteyneri  ya da  macOS sandbox-exec
  │    ├─ ağ:     yalnızca süzgeçli vekil → Evren geçidi
  │    ├─ yazma:  yalnızca çalışma dizini + kendi dalı
  │    └─ gizli:  .env, secrets/, ~/.ssh, ~/.aws ... görünmez
  ├─ claude -p  (model: deepseek-v4.1-flash)
  └─ sonuç + kullanım kaydı + git bütünlük denetimi
```

## Neden tek bir modele bağlı kalmıyoruz?

OpenAI, Anthropic ve Google gibi sağlayıcıların öncü (frontier) modelleri çok yeteneklidir ve kötüye kullanımı önlemek için güvenlik önlemleriyle gelir. Bu önlemler gereklidir, ama siber güvenlik alanında bazen zararsız ve meşru işlere de takılabilir: kendi kodunuzdaki bir açığı düzeltmek, bir güvenlik testi yazmak ya da bir günlük kaydını çözümlemek gibi. Kurum içinde (on-prem) çalıştırılan modeller, kuralları kurumun kendi ihtiyacına göre belirlenebildiği için bu tür işlerde daha uygun olabilir.

Bu yüzden doğru yaklaşımın tek bir modele bağlanmak değil, **her işi ona uygun modele vermek** olduğunu düşünüyoruz. kapsul bugün Claude ve Evren Platformu ile çalışır; ilerleyen sürümlerde başka sağlayıcıları ve kurum içi modelleri de destekleyebilir.

- Bugün hangi işin hangi modele gideceğini [`[[routes]]` kurallarıyla](examples/config.toml) siz belirlersiniz. Örnek yapılandırma `security` etiketli işleri Claude'a bırakır; isterseniz bir Evren modeline yönlendirebilirsiniz.
- Evren geçidinin de kendi içerik süzgeci vardır ve güvenlikle ilgili bazı istemleri reddedebilir.
- kapsul hiçbir modelin ya da platformun güvenlik önlemini aşmaya çalışmaz. Yalnızca yetkili olduğunuz sistemlerde, meşru işler için kullanın.

## Projenin amacı

kapsul'u bağımsız bir açık kaynak geliştiricisi olarak yazıyorum. Amacım Evren Platformu'nun kaynaklarını sömürmek değil; platformu geliştiricilerin günlük işine taşıyarak **kullanımını yaygınlaştırmak ve artırmak**.

- **Platformun kurallarına uyar.** Herkes kendi hesabı ve kendi anahtarıyla çalışır. kapsul kotayı platformdan okuyup gösterir, aynı anda çalışan iş sayısını sınırlar; kotayı ya da kullanım sınırlarını aşmaya yönelik bir özelliği yoktur.
- **Yapay zekâ sağlayıcılarına rakip değildir.** Claude bu akışın temel parçasıdır: zor işleri yapar ve sonuçları inceler. Evren modelleri rutin işleri üstlenir. Amaç birini diğerinin yerine koymak değil, birlikte verimli kullanmaktır.

Evren ekibinden ya da sağlayıcılardan gelecek geri bildirime açığım; bir [issue](https://github.com/suleymanozyilmaz/kapsul/issues) açmanız yeterli.

## Kurulum

Gereksinimler:
- Python 3.11+ ve git
- Bir Evren hesabı ve LLM API anahtarı (Evren panelinden alınır)
- Yalıtılmış ortamı kurmak için aşağıdakilerden biri:

| Sistem | Yalıtımı sağlayan araç |
|---|---|
| Linux | Docker ya da Podman |
| Windows | Docker Desktop (WSL 2, Linux konteynerleri) ya da Podman Desktop |
| macOS | Docker Desktop / Podman, ya da ek kurulum gerektirmeyen yerleşik `sandbox-exec` |

İsteğe bağlı olanlar:
- **[GitHub CLI](https://cli.github.com) (`gh`):** issue'ları GitHub'dan okumak ve taslak PR açmak için.
- **Claude Code:** `/kapsul` becerisi ve macOS `sandbox-exec` arka ucu için makinenizde kurulu olmalı. Konteyner imajında zaten bulunur.

```sh
pipx install git+https://github.com/suleymanozyilmaz/kapsul   # ya da: uv tool install git+https://...
kapsul init                # API anahtarını sorar, modeli listeden seçtirir, günlük limiti platformdan alır
kapsul doctor --network    # her şey yerinde mi, anahtar geçerli mi?
```

Konteyner imajı (`kapsul-agent`) ilk çalıştırmada yerelde kendiliğinden oluşturulur. İçinde Claude Code, git, python3 ve make bulunur. İsterseniz önceden `kapsul image build` ile de oluşturabilirsiniz.

## İş listesi: Evren'e devret, Claude'a kontrol ettir

<p align="center"><img src="docs/assets/terminal.svg" width="760" alt="Örnek oturum: kapsul tasks github, kapsul queue github ve kapsul review approve komutlarının çıktısı"></p>

```sh
kapsul tasks github            # plan: her görevin önceliği (etiketten) ve modeli (kuraldan)
kapsul queue github            # devret → yalıtılmış ortamda test → başarısızsa çıktıyla tekrar → gerekirse üst model
kapsul review list             # durumlar ve harcanan belirteçler
kapsul review show gh-42       # Claude'un okuduğu kısa paket: görev, ajan raporu, test sonucu, diff
kapsul review approve gh-42    # dalı gönderir, taslak PR açar (--no-pr: yalnızca onayla)
kapsul review reject gh-42 -m "Boş liste durumunu da ele al"   # geri bildirimle Evren'e bir tur daha
kapsul review done gh-43       # Claude'un kendi yaptığı işi kapat  ·  drop: vazgeç (--clean: dalı da sil)
```

- **Kaynak:** `github` (bulunduğunuz deponun açık issue'ları), `github:sahip/depo` ya da yerel bir markdown dosyası veya dizini. Markdown'da her `## ` başlığı bir görevdir; altına isteğe bağlı `labels:` ve `id:` satırları yazılır ([örnek](examples/tasks.md)). `--label bug`, `--only a,b`, `--limit 20` ile süzebilirsiniz.
- **Yönlendirme:** yapılandırmadaki `[[routes]]` kurallarıyla yapılır; issue etiketinin eşleştiği ilk kural geçerli olur. Örnek: `bug` → deepseek, `feature` → glm, `security`/`architecture` → `claude`. `claude`'a yönlendirilen işler devredilmez, onları Claude oturumda kendisi yapar. Hiçbir kurala uymayan işler varsayılan modele gider.
- **Öncelik:** `p0` > `critical` > `p1` > `high` > `p2` > `medium` > `p3` > `low` etiketlerinden okunur. İşler bu sırayla çalışır, aynı anda en fazla `max_concurrent` (varsayılan 2) iş yürür.
- **Ön kontrol:** projenin testleri (`make test`, `go test ./...`, `npm test`, `cargo test` ya da `--check`/`check_command`) **yalıtılmış ortamın içinde** çalışır. Test geçmezse ajan, hata çıktısıyla aynı dalda bir tur daha dener. `escalate_model` verildiyse son tur o modelle yapılır, verilmediyse iş Claude'a kalır.
- **Yeniden çalıştırma:** işlenmiş görevler atlanır. `--redo ID` görevi dalını silip baştan çalıştırır. Var olan dalda devam etmek için `review reject` kullanılır.
- **Claude Code ile:** `kapsul skill install` komutu `/kapsul` becerisini kurar (`--project` yalnızca bu depo için kurar). Claude Code'da `/kapsul github` yazdığınızda Claude planı gösterir ve onayınızı alır. Sonra kuyruğu çalıştırır, `claude`'a yönlendirilen işleri kendisi yapar ve diğerlerini yalnızca inceleme paketlerinden kontrol eder. Kod tabanını gezmez, testleri yeniden koşmaz; tasarruf buradan gelir. Taslak PR açmadan önce de sizden onay ister.

## Tek iş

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

## Kota ve modeller

```sh
kapsul usage
# Evren platform (live):
#   today 412,880 / 25,000,000 tokens (1.7%), 24,587,120 left; resets 2026-12-23 03:00 (local time)
#   5-minute window: 0 / 2,500,000 tokens, level ok
#   concurrent requests: 0 / 8
#   credits remaining: 1,079.91
kapsul models                  # geçitteki modeller (* = varsayılan)
```

- **Kota platformdan okunur.** Günlük limit hesaba göre değişir ve zamanla değişebilir, bu yüzden kapsul onu sabit bir sayı olarak tutmaz; platformun `/v1/quota` ucundan canlı okur. Altında kapsul'un kendi iş kaydı da listelenir (`--offline`: yalnızca bu kayıt). `quota_threshold = 0.9` verirseniz platformdaki kullanım %90'a ulaşınca yeni iş başlamaz.
- **Modeller:** varsayılan model `deepseek-v4.1-flash`. `kapsul init` ile değiştirebilir, tek bir iş için `--model` ile başka model seçebilirsiniz. Her model Claude Code'un araç kullanımını desteklemeyebilir; yeni bir modeli önce küçük bir işle deneyin.
- **Eşzamanlılık:** platformun bildirdiği eşzamanlı istek sınırını `kapsul usage` gösterir. kapsul varsayılan olarak aynı anda 2 iş çalıştırır; `max_concurrent` ile artırabilirsiniz.
- **Veri:** istemler ve yanıtlar geçitte işlenir. Geçidin içerik süzgeci güvenlikle ilgili istemleri reddedebilir. Maskelenmemiş hassas veriyi görev metnine koymayın.

## Yapılandırma

`kapsul init` yapılandırma dosyasını oluşturur. Dosyanın yerini `kapsul doctor` gösterir: Linux ve macOS'ta `~/.config/kapsul/config.toml`, Windows'ta `%APPDATA%\kapsul\config.toml`. Bütün ayarlar, `[queue]` ve `[[routes]]` örnekleriyle birlikte, [examples/config.toml](examples/config.toml) dosyasında açıklamalı olarak duruyor.

API anahtarı bu dosyada tutulmaz. `kapsul init` onu yalnızca sizin okuyabildiğiniz ayrı bir `credentials` dosyasına yazar. Ortam değişkeni olarak da verebilirsiniz (CI için uygundur):

| Değişken | Anlamı |
|---|---|
| `EVREN_API_KEY` | Evren API anahtarı (eski adı `EVREN_API` de geçerli) |
| `EVREN_ENDPOINT` | Geçit ucu, `ana-makine:port` biçiminde. Varsayılanı `evren-llmapi.ssyz.org.tr:443` (eski adı `EVREN_UC` de geçerli) |
| `EVREN_MODEL`, `EVREN_DAILY_QUOTA`, `EVREN_QUOTA_THRESHOLD` | Model ve kota ayarlarını ezer |
| `KAPSUL_BACKEND`, `KAPSUL_IMAGE`, `KAPSUL_CA_FILE` | Yalıtılmış ortam ayarlarını ezer |

**Kurumsal CA:** Geçidin TLS sertifikası kurumsal bir kök sertifika gerektiriyorsa `kapsul init --ca-file /yol/ca.pem` kullanın. Yalıtılmış ortama yalnızca bu tek dosya açılır.

**Ek araç zincirleri:** Temel imajda Go, Rust gibi araçlar yok. Gerekirse `FROM kapsul-agent:latest` ile kendi imajınızı oluşturun ([örnek](examples/Dockerfile.go)) ve `[run] image = "..."` ayarıyla onu seçin. Ön kontroldeki testler de bu imajda koşar. Yalıtılmış ortamda ağ kapalı olduğundan bağımlılıklar önceden indirilmiş olmalı (ör. `vendor/` dizini ya da imaja eklenmiş paketler).

## Bütün komutlar

| Komut | Ne yapar |
|---|---|
| `kapsul init` | Uç, API anahtarı, model ve günlük limit (bir kez) |
| `kapsul run` | Tek bir görevi yalıtılmış ortamda çalıştırır |
| `kapsul tasks KAYNAK` | Görevleri öncelik ve yönlendirilecek modelle listeler |
| `kapsul queue KAYNAK` | Görevleri Evren modellerine dağıtır, yalıtılmış ortamda test eder, gerekirse tekrarlatır |
| `kapsul review list/show/approve/reject/done/drop` | Devredilen işleri inceler ve kapatır |
| `kapsul skill install` | Claude Code için `/kapsul` becerisini kurar |
| `kapsul models` | Geçitteki modelleri listeler |
| `kapsul usage` | Platformun canlı kotası ve kapsul'un iş kaydı |
| `kapsul doctor [--network]` | Kurulumu, yalıtılmış ortamları ve anahtarı denetler |
| `kapsul image build` | Ajan imajını yeniden oluşturur |
| `kapsul cleanup` | Yarıda kalan işlerden kalan konteyner ve ağları siler |

## Çıkış kodları

| Kod | Anlamı |
|---|---|
| 0 | Başarılı |
| 1 | Ajan hata ile bitti ya da sonuç alınamadı |
| 2 | Kullanım ya da yapılandırma hatası |
| 3 | Kota eşiği aşıldı ya da eşzamanlı iş sınırı dolu |
| 5 | **Güvenlik uyarısı:** git kancaları ya da yapılandırması değişti, ya da başka bir dal taşındı. Ayrıntıyı okumadan o dizinde git çalıştırmayın |
| 130/143 | Ctrl-C / SIGTERM ile durduruldu |

## Sınırlar

- Taslak PR yalnızca GitHub'da (`gh` ile) açılır; GitLab şimdilik desteklenmiyor. `--no-pr` ile her depoda onaylayabilirsiniz.
- kapsul şimdilik yalnızca Evren geçidiyle çalışır; ilerleyen sürümlerde bu değişebilir.
- Ajanın yaptığı değişiklikler testlerden geçse bile birleştirmeden önce mutlaka incelenmeli; kapsul hiçbir şeyi kendiliğinden birleştirmez.

## Geliştirme

```sh
git clone https://github.com/suleymanozyilmaz/kapsul && cd kapsul
pip install -e .
python -m unittest discover -s tests -t tests
```

Konteyner testleri çalışan bir Docker ya da Podman gerektirir, macOS yalıtım testleri de macOS gerektirir. Bunlar yoksa testler atlanır. Ayrıntılar [CONTRIBUTING.md](CONTRIBUTING.md) dosyasında.

## Lisans

[MIT](LICENSE)
