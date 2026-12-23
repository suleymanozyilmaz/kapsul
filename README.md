<p align="center">
  <img src="docs/assets/hero.svg" width="880" alt="kapsul: Planlama ve inceleme ana modelde, rutin kodlama yardımcı modellerde. Görevler izole ortamlarda yürütülür.">
</p>

<p align="center">
  <a href="https://github.com/suleymanozyilmaz/kapsul/actions/workflows/ci.yml"><img src="https://github.com/suleymanozyilmaz/kapsul/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/platform-Linux%20%C2%B7%20macOS%20%C2%B7%20Windows-6E56CF" alt="Linux · macOS · Windows">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-D97757" alt="MIT"></a>
</p>

<p align="center"><a href="README.en.md">English</a> · <a href="docs/guvenlik.md">Güvenlik modeli</a> · <a href="CONTRIBUTING.md">Katkıda bulunma</a></p>

> **Bağımsız proje:** kapsul, Evren Platformu'nun resmî bir bileşeni değildir ve platformu işleten kuruluşlarla kurumsal bir bağlantısı bulunmaz. Evren LLM API'ye kendi hesabınız ve API anahtarınız üzerinden erişir. Kullanım, hesabınızın ve platformun geçerli koşullarına tabidir.



https://github.com/user-attachments/assets/bd929b2f-aa06-44fc-a517-e0d5133e8de9



## Genel bakış

**kapsul**, Evren LLM altyapısını yazılım geliştirme iş akışlarına entegre eden, çoklu model ve yapay zekâ ajanı orkestrasyonu sağlayan açık kaynaklı bir geliştirici aracıdır.

Claude Code ile yürütülen süreçlerde planlama, mimari değerlendirme ve sonuçların incelenmesi ana model tarafından gerçekleştirilir. Hata düzeltme, test güncelleme ve rutin kodlama gibi görevler ise [Evren LLM API](https://evren.ssyz.org.tr) üzerinden erişilebilen yardımcı modellere devredilebilir. kapsul, görevleri yapılandırmada tanımlanan kurallara göre uygun modellere yönlendirerek farklı model yeteneklerinin aynı geliştirme iş akışında kullanılmasını sağlar.

<p align="center">
  <img src="docs/assets/flow.svg" width="900" alt="İş akışı: Ana model görevleri planlar; onaylanan görevler etiket ve yönlendirme kurallarına göre yardımcı modellere atanır; ajanlar izole ortamlarda kod yazar ve testleri çalıştırır; ana model inceleme paketini değerlendirir ve kullanıcı onayıyla taslak PR açılır.">
</p>

Görevler ana Git çalışma dizininden ayrılmış çalışma alanlarında yürütülür. Tamamlanan işler; görev tanımı, ajan raporu, test sonuçları ve kod değişikliklerini içeren bir inceleme paketi olarak sunulur. Kullanıcı veya ana model, değişiklikleri değerlendirdikten sonra görevi onaylayabilir ya da geri bildirimle yeniden çalıştırabilir.

kapsul iki temel kullanım biçimi sunar:

- **İş listesi:** GitHub issue'larını veya Markdown dosyalarındaki görevleri kurallara göre modeller arasında dağıtır, izole ortamda çalıştırır ve incelemeye hazırlar. Claude Code'daki `/kapsul` becerisiyle süreç aynı oturumdan yönetilebilir.
- **Tek görev:** `kapsul run` komutuyla bir görev, seçilen Evren modeli kullanılarak izole bir çalışma ortamında yürütülür.

## Neden kapsul?

Yazılım geliştirme görevleri aynı model kabiliyetlerini ve kaynakları gerektirmez. Bir hata düzeltme veya test güncelleme işi ile mimari değerlendirme ya da güvenlik incelemesi farklı yaklaşımlar gerektirebilir. kapsul, bu ayrımı yapılandırılabilir görev yönlendirmesiyle yönetir:

- Rutin geliştirme görevleri, Evren LLM API üzerinden erişilebilen uygun yardımcı modellere devredilebilir.
- Planlama, mimari kararlar ve hassas incelemeler ana modelin kontrolünde tutulabilir.
- Ajan çıktıları, test sonuçları ve kod farkları bir inceleme paketinde toplanır; değişiklikler kullanıcı onayı olmadan ana dala birleştirilmez.
- Görevler ana çalışma dizininden ayrılmış ortamlarda yürütülerek geliştirme sürecine ek bir izolasyon katmanı sağlanır.

## Mimari ve iş akışı

kapsul, ana model ile yardımcı modeller arasında görev ayrımı yapar:

- **Ana model:** Görevleri planlar; mimari ve güvenlik açısından hassas işleri yürütür; yardımcı modellerin ürettiği sonuçları inceler.
- **Yardımcı modeller:** Yönlendirme kurallarına uyan rutin geliştirme görevlerini yerine getirir.
- **Görev yönlendirme:** GitHub issue etiketleri ve `[[routes]]` yapılandırması kullanılarak gerçekleştirilir.
- **İnceleme:** Görev çıktıları, test sonuçları ve Git diff bilgisi inceleme paketinde bir araya getirilir. Onay verilmeden değişiklikler ana dala birleştirilmez.

Örnek yürütme akışı:

```text
kapsul run gorev.md
  ├─ yeni dal ve çalışma dizini:  ../projem.kapsul/<iş>  (kapsul/<iş>)
  ├─ yalıtılmış ortam:  Docker/Podman konteyneri veya macOS sandbox-exec
  │    ├─ ağ:     yapılandırılmış vekil üzerinden Evren geçidi
  │    ├─ yazma:  göreve ayrılmış çalışma dizini
  │    └─ gizli:  yapılandırmaya göre erişimi kısıtlanan dosyalar
  ├─ claude -p  (model: deepseek-v4.1-flash)
  └─ sonuç + kullanım kaydı + Git bütünlük denetimi
```

## Güvenlik ve izolasyon

kapsul, ajanların görev sırasında kullandığı çalışma alanını ana geliştirme ortamından ayırmak için işletim sistemi seviyesinde izolasyon mekanizmalarından yararlanır. Desteklenen arka uçlar Docker, Podman ve macOS'ta `sandbox-exec` seçeneğidir.

| Ajanın erişebildiği işlemler | İzolasyon politikasıyla kısıtlanan işlemler |
|---|---|
| Göreve ayrılmış çalışma alanındaki dosyaları okuma ve değiştirme | Ana proje dizinine ve diğer yerel dosyalara erişim |
| Testleri çalıştırma ve kendi dalına commit atma | Ana çalışma dalını doğrudan değiştirme |
| Yapılandırılmış ağ yolu üzerinden Evren geçidine erişme | İzin verilmeyen ağ hedeflerine erişim |
| | `.env`, `~/.ssh` ve `~/.aws` gibi hassas dosyalara erişim |

Gerçek erişim sınırları kullanılan arka uca, işletim sistemine ve yapılandırmaya bağlıdır. Özellikle izin verilen komutlar proje kodunu çalıştırabileceğinden, yalnızca komut izin listesine güvenmek yeterli bir güvenlik sınırı oluşturmaz. Depo içeriğinde veya issue metinlerinde bulunan kötü amaçlı talimatlar istem enjeksiyonu riskine yol açabilir. İzolasyon bu riski azaltmayı hedefler; ancak tek başına mutlak güvenlik garantisi değildir.

Ajanın ürettiği kodu birleştirmeden veya çalıştırmadan önce inceleyin. Güvenlik varsayımları, arka uçlara göre farklılıklar ve bilinen sınırlamalar için [Güvenlik Modeli](docs/guvenlik.md) belgesine bakın.

## Çoklu model yaklaşımı

Farklı modeller; kod üretimi, hata analizi, test yazımı ve mimari değerlendirme gibi görevlerde farklı yetenek ve performans özellikleri sunar. kapsul, tüm görevleri tek bir modele yönlendirmek yerine görev türüne göre model seçimi yapılmasını sağlar.

Mevcut sürümde Claude Code ana geliştirme ve inceleme ortamı, Evren LLM API ise yardımcı modellere erişim katmanı olarak kullanılır. İlerleyen sürümlerde başka sağlayıcıların ve kurum içi modellerin desteklenmesi hedeflenmektedir.

- Hangi görevlerin hangi modellere yönlendirileceği [`[[routes]]` kurallarıyla](examples/config.toml) belirlenir. Örnek yapılandırmada `security` etiketli işler Claude'a yönlendirilir; kurallar ihtiyaca göre değiştirilebilir.
- Evren geçidi kendi içerik filtrelerini uygular ve bazı istemleri reddedebilir.
- kapsul, model veya platform güvenlik kontrollerini aşmaya çalışmaz. Aracı yalnızca yetkili olduğunuz sistemlerde ve meşru geliştirme amaçlarıyla kullanın.

## Evren ekosistemi ve entegrasyon

kapsul, Evren LLM altyapısının yazılım geliştirme araçları ve otomasyon iş akışlarıyla birlikte kullanılmasını kolaylaştırmak amacıyla geliştirilmiştir. Evren'in [LLM Inference servisi](https://evren.ssyz.org.tr/llm-inference), farklı modellere ortak bir API entegrasyon noktası üzerinden erişim sunar. [Explore sayfası](https://evren.ssyz.org.tr/explore) ise platformda keşfedilebilen model seçeneklerini incelemek için başlangıç noktasıdır.

kapsul bu altyapıyı görev yönlendirme ve izole ajan çalıştırma mekanizmalarıyla birleştirir. Böylece geliştiriciler, farklı modelleri tek tek uygulamalarına entegre etmek yerine, görev türüne göre model seçimini kapsul yapılandırması üzerinden yönetebilir.

Projenin ekosisteme katkı hedefleri şunlardır:

- Evren LLM servislerinin mevcut yazılım geliştirme süreçlerine entegrasyonunu kolaylaştırmak.
- Farklı modellerin görev bazlı kullanımını ve karşılaştırılmasını desteklemek.
- Evren altyapısıyla yeni geliştirme, test ve otomasyon senaryolarının oluşturulmasını teşvik etmek.
- Açık kaynak bir entegrasyon katmanı sağlayarak Evren'in geliştirici ekosisteminin büyümesine katkıda bulunmak.

kapsul bağımsız bir açık kaynak projesidir; Evren Platformu'nun resmî ürünü veya bileşeni değildir. Platforma erişim, kullanıcının kendi hesabı ve API anahtarı üzerinden sağlanır.

## Kurulum

### Gereksinimler

- Python 3.11 veya üzeri
- Git
- Evren hesabı ve Evren panelinden alınmış LLM API anahtarı
- Aşağıdaki izolasyon seçeneklerinden biri:

| İşletim sistemi | Desteklenen izolasyon araçları |
|---|---|
| Linux | Docker veya Podman |
| Windows | Docker Desktop (WSL 2, Linux konteynerleri) veya Podman Desktop |
| macOS | Docker Desktop, Podman veya yerleşik `sandbox-exec` |

### İsteğe bağlı bileşenler

- **[GitHub CLI](https://cli.github.com) (`gh`):** GitHub issue'larını okumak ve taslak pull request açmak için.
- **Claude Code:** `/kapsul` becerisini ve macOS `sandbox-exec` arka ucunu yerel makinede kullanmak için gereklidir. Konteyner imajında Claude Code zaten bulunur.

### Yükleme

kapsul, [pipx](https://pipx.pypa.io) ile kurulur. macOS'ta pipx yoksa önce onu kurun, ardından yeni bir terminal açın (diğer sistemler için pipx belgelerine bakın):

```sh
brew install pipx && pipx ensurepath
```

kapsul'u kurup yapılandırın:

```sh
pipx install git+https://github.com/suleymanozyilmaz/kapsul   # alternatif: uv tool install git+https://...
kapsul init                # API anahtarını yapılandırır, model seçtirir ve günlük limiti platformdan alır
kapsul doctor --network    # kurulumu ve API bağlantısını denetler
```

`kapsul-agent` konteyner imajı ilk çalıştırmada yerel ortamda oluşturulur. İmaj Claude Code, Git, Python 3 ve make araçlarını içerir. İmajı önceden oluşturmak için:

```sh
kapsul image build
```

## İş listesiyle çalışma

Bu kipte kapsul, GitHub issue'larını veya yerel Markdown görev listesini okur; görevleri öncelik ve yönlendirme kurallarına göre sıraya alır, yardımcı modellerde çalıştırır ve sonuçları incelemeye sunar.

<p align="center"><img src="docs/assets/terminal.svg" width="760" alt="kapsul tasks, queue ve review komutlarını gösteren örnek terminal oturumu"></p>

```sh
kapsul tasks github            # görevleri, öncelikleri ve hedef modelleri listeler
kapsul queue github            # görevleri çalıştırır ve test sonuçlarını toplar
kapsul review list             # görev durumlarını ve kullanım bilgilerini listeler
kapsul review show gh-42       # görev, ajan raporu, test sonucu ve diff bilgilerini gösterir
kapsul review approve gh-42    # dalı gönderir ve taslak PR açar (--no-pr: PR açmadan onaylar)
kapsul review reject gh-42 -m "Boş liste durumunu da ele al"   # geri bildirimle görevi yeniden çalıştırır
kapsul review done gh-43       # ana modelin tamamladığı işi kapatır
kapsul review drop gh-43       # görevi bırakır (--clean dalı da siler)
```

### Görev kaynakları ve filtreleme

- **Kaynak:** `github` (geçerli deponun açık issue'ları), `github:sahip/depo` veya yerel bir Markdown dosyası/dizini. Markdown dosyalarında her `## ` başlığı bir görevi temsil eder. İsteğe bağlı `labels:` ve `id:` alanları kullanılabilir ([örnek](examples/tasks.md)). `--label bug`, `--only a,b` ve `--limit 20` seçenekleriyle filtreleme yapılabilir.
- **Yönlendirme:** `[[routes]]` kuralları kullanılır. Issue etiketleri sırayla değerlendirilir ve eşleşen ilk kural uygulanır. Örnek: `bug` → deepseek, `feature` → glm, `security`/`architecture` → `claude`. `claude` hedefine yönlendirilen görevler yardımcı modele devredilmez; Claude Code oturumunda yürütülür. Hiçbir kuralla eşleşmeyen görevler varsayılan modele gönderilir.
- **Öncelik:** `p0` > `critical` > `p1` > `high` > `p2` > `medium` > `p3` > `low` etiket sırası kullanılır. Görevler bu sıraya göre işlenir. Eşzamanlı görev sayısı `max_concurrent` ile sınırlandırılır (varsayılan: 2).
- **Testler:** Proje testleri (`make test`, `go test ./...`, `npm test`, `cargo test` veya `--check`/`check_command`) izole ortamda çalıştırılır. Testler başarısız olursa ajan hata çıktısını kullanarak aynı dalda yeniden deneme yapar. `escalate_model` tanımlanmışsa son deneme bu modelle yapılır; aksi durumda görev Claude'a bırakılır.
- **Yeniden çalıştırma:** Daha önce işlenmiş görevler varsayılan olarak atlanır. `--redo ID` ilgili görev dalını silerek görevi baştan başlatır. Mevcut dal üzerinde devam etmek için `review reject` kullanılabilir.
- **Claude Code entegrasyonu:** `kapsul skill install` komutu `/kapsul` becerisini kurar (`--project` yalnızca geçerli depo için kurulum yapar). Claude Code'da `/kapsul github` komutu çalıştırıldığında Claude görev planını sunar ve kullanıcı onayı ister. Ardından kuyruğu yürütür, kendisine yönlendirilen görevleri üstlenir ve yardımcı modellerin sonuçlarını inceleme paketleri üzerinden değerlendirir. Taslak PR açılmadan önce de kullanıcı onayı alınır.

## Tek görev çalıştırma

Bir Git deposunun içindeyken tek bir görevi aşağıdaki yöntemlerden biriyle başlatabilirsiniz:

```sh
kapsul run gorev.md
kapsul run -m "parser_test.go dosyasındaki başarısız testi düzelt ve commit oluştur"
echo "README dosyasını güncelle" | kapsul run -
```

Her görev için `kapsul/<iş-kimliği>` biçiminde yeni bir dal oluşturulur. Çalışma alanı, deponun yanındaki `<depo>.kapsul/<iş-kimliği>` dizininde tutulur. Böylece ana çalışma dizini ve `main` dalı doğrudan değiştirilmez. Görev tamamlandığında değişiklikleri inceleyebilir ve uygun bulursanız kendiniz birleştirebilirsiniz:

```sh
git log --oneline main..kapsul/20261222-101500
git diff main...kapsul/20261222-101500
git merge kapsul/20261222-101500
git worktree remove ../projem.kapsul/20261222-101500
```

### Sık kullanılan seçenekler

| Seçenek | Açıklama |
|---|---|
| `--id fix-42` | Görev kimliği; dal adı olarak da kullanılır (`kapsul/fix-42`) |
| `--worktree YOL` | Var olan bir çalışma dizinini kullanır. `main`, `master`, `dev` ve `develop` korumalı dallarında kullanılamaz. |
| `--base origin/dev` | Yeni dalın oluşturulacağı başlangıç noktasını belirtir. |
| `--max-turns 30` | Ajan için tur sınırını belirler (varsayılan: 60). |
| `--model AD` | Yalnızca bu görev için kullanılacak modeli belirtir. Modeller `kapsul models` ile listelenir. |
| `--profile go` | Araç profilini belirler. Belirtilmezse proje dosyalarına göre `go`, `node`, `python`, `rust` veya `make` seçilir. |
| `--backend docker` | İzolasyon arka ucunu seçer: `auto`, `docker`, `podman` veya `macos`. |

## Kota ve modeller

```sh
kapsul usage
# Evren platform (live):
#   today 412,880 / 25,000,000 tokens (1.7%), 24,587,120 left; resets 2026-12-23 03:00 (local time)
#   5-minute window: 0 / 2,500,000 tokens, level ok
#   concurrent requests: 0 / 8
#   credits remaining: 1,079.91
kapsul models                  # geçitte kullanılabilir modelleri listeler (* = varsayılan)
```

- **Kota bilgisi:** Günlük limit hesap bazında belirlenir ve değişebilir. kapsul, limiti sabit bir değer olarak saklamak yerine platformun `/v1/quota` uç noktasından okur. Platform kotasının altında kapsul'un kendi görev kullanım kaydı da gösterilir. `--offline` seçeneği yalnızca yerel kaydı görüntüler. `quota_threshold = 0.9` ayarı, platform kullanım oranı %90'a ulaştığında yeni görev başlatılmasını engeller.
- **Model seçimi:** Varsayılan model `deepseek-v4.1-flash` olarak ayarlanmıştır. Model `kapsul init` ile değiştirilebilir; tek bir görev için `--model` seçeneği kullanılabilir. Her model Claude Code araç kullanımını desteklemeyebilir. Yeni modelleri önce küçük ve düşük riskli bir görevle doğrulayın.
- **Eşzamanlılık:** `kapsul usage`, platformun bildirdiği eşzamanlı istek sınırını gösterir. kapsul varsayılan olarak aynı anda iki görev çalıştırır. Bu değer `max_concurrent` ile değiştirilebilir.
- **Veri işleme:** İstemler ve yanıtlar Evren geçidi üzerinden işlenir. Geçidin içerik filtreleri bazı güvenlik odaklı istemleri reddedebilir. Görev tanımlarına maskeleme yapılmamış hassas veri eklemeyin.

## Yapılandırma

`kapsul init` yapılandırma dosyasını oluşturur. Dosyanın konumunu `kapsul doctor` komutuyla öğrenebilirsiniz:

- Linux ve macOS: `~/.config/kapsul/config.toml`
- Windows: `%APPDATA%\kapsul\config.toml`

Tüm ayarlar ile `[queue]` ve `[[routes]]` örnekleri açıklamalı olarak [examples/config.toml](examples/config.toml) dosyasında yer alır.

API anahtarı yapılandırma dosyasında tutulmaz. `kapsul init`, anahtarı yalnızca kullanıcının okuyabildiği ayrı bir `credentials` dosyasına yazar. Anahtar, CI ortamlarında kullanılmak üzere ortam değişkeniyle de sağlanabilir.

| Değişken | Açıklama |
|---|---|
| `EVREN_API_KEY` | Evren API anahtarı (`EVREN_API` eski adı da desteklenir). |
| `EVREN_ENDPOINT` | `ana-makine:port` biçimindeki geçit adresi. Varsayılan: `evren-llmapi.ssyz.org.tr:443` (`EVREN_UC` eski adı da desteklenir). |
| `EVREN_MODEL`, `EVREN_DAILY_QUOTA`, `EVREN_QUOTA_THRESHOLD` | Model ve kota ayarlarını geçersiz kılar. |
| `KAPSUL_BACKEND`, `KAPSUL_IMAGE`, `KAPSUL_CA_FILE` | İzolasyon arka ucu ve imaj ayarlarını geçersiz kılar. |

**Kurumsal CA sertifikası:** Geçidin TLS sertifikası kurum içi bir kök sertifikaya bağlıysa `kapsul init --ca-file /yol/ca.pem` seçeneğini kullanın. Bu dosya izole ortama ayrıca açılır.

**Ek araç zincirleri:** Varsayılan imaj Go ve Rust gibi araç zincirlerini içermez. Bu araçlara ihtiyaç duyuyorsanız `FROM kapsul-agent:latest` kullanarak özel bir imaj oluşturabilir ([örnek](examples/Dockerfile.go)) ve `[run] image = "..."` ayarıyla seçebilirsiniz. Ön kontrol testleri de seçilen imajda çalıştırılır. İzole ortamda ağ erişimi kısıtlandığından, gerekli bağımlılıkların önceden indirilmiş olması gerekir (ör. `vendor/` dizini veya imaja eklenen paketler).

## CLI komutları

| Komut | Açıklama |
|---|---|
| `kapsul init` | Geçit adresini, API anahtarını, modeli ve günlük limiti yapılandırır. |
| `kapsul run` | Tek bir görevi izole ortamda çalıştırır. |
| `kapsul tasks KAYNAK` | Görevleri öncelik ve hedef model bilgileriyle listeler. |
| `kapsul queue KAYNAK` | Görevleri modeller arasında dağıtır, izole ortamda test eder ve gerektiğinde yeniden çalıştırır. |
| `kapsul review list/show/approve/reject/done/drop` | Devredilen görevlerin incelenmesini ve durum yönetimini sağlar. |
| `kapsul skill install` | Claude Code için `/kapsul` becerisini kurar. |
| `kapsul models` | Geçitte kullanılabilir modelleri listeler. |
| `kapsul usage` | Platform kotasını ve kapsul'un yerel görev kullanım kaydını gösterir. |
| `kapsul doctor [--network]` | Kurulumu, izolasyon araçlarını ve API bağlantısını denetler. |
| `kapsul image build` | Ajan konteyner imajını oluşturur. |
| `kapsul cleanup` | Yarım kalan görevlerden kalan konteyner ve ağ kaynaklarını temizler. |

## Çıkış kodları

| Kod | Açıklama |
|---|---|
| `0` | İşlem başarılı. |
| `1` | Ajan hata ile tamamlandı veya sonuç üretilemedi. |
| `2` | Kullanım ya da yapılandırma hatası. |
| `3` | Kota eşiğine ulaşıldı veya eşzamanlı görev sınırı dolu. |
| `5` | **Güvenlik uyarısı:** Git kancaları veya yapılandırması değişti ya da başka bir dal taşındı. Ayrıntıları incelemeden ilgili dizinde Git komutu çalıştırmayın. |
| `130` / `143` | İşlem Ctrl-C veya SIGTERM ile durduruldu. |

## Bilinen kısıtlar

- Taslak pull request oluşturma şu anda yalnızca GitHub ve GitHub CLI (`gh`) üzerinden desteklenir. GitLab entegrasyonu henüz bulunmamaktadır. `--no-pr` seçeneğiyle PR oluşturmadan onay verebilirsiniz.
- Mevcut sürüm yalnızca Evren geçidiyle çalışır.
- Testlerin başarılı olması, üretilen değişikliklerin doğru veya güvenli olduğunu tek başına garanti etmez. Birleştirmeden önce tüm değişiklikleri inceleyin. kapsul değişiklikleri otomatik olarak ana dala birleştirmez.

## Geliştirme

```sh
git clone https://github.com/suleymanozyilmaz/kapsul && cd kapsul
pip install -e .
python -m unittest discover -s tests -t tests
```

Konteyner testleri için çalışan bir Docker veya Podman kurulumu gerekir. macOS izolasyon testleri yalnızca macOS üzerinde çalıştırılabilir. Gerekli ortam bulunmadığında ilgili testler atlanır. Katkı süreci ve ek bilgiler için [CONTRIBUTING.md](CONTRIBUTING.md) dosyasına bakın.

## Lisans

[MIT](LICENSE)
