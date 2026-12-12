# Инфраструктура: ID ресурсов

Ресурсы созданы Terraform-ом (`infra/environments/{dev,prod}`), state хранится в бакете `mp-tfstate-orisbek-2026`.
Актуальные значения всегда можно получить командой `terraform output` в каталоге окружения
(креды: `. .\infra\scripts\tf-env.ps1`).

- Cloud ID: `b1gi5rg3i3p0a6qgg4o1`
- Folder ID: `b1gjsp8t95jd8v4ikq2f` (dev и prod в одном каталоге, ресурсы различаются суффиксом `-dev` / `-prod`)
- Зона по умолчанию: `ru-central1-a`

## Сеть

| Ресурс | dev | prod |
|---|---|---|
| Сеть (`mp-vpc-<env>`) | `enp5m8pbi7eftao8q54b` | `enp1ihvv6clskuuv57ar` |
| public-a — 10.0.1.0/24, ru-central1-a | `e9bct3dn9vae2is4i47q` | `e9b91m1g1mgi5a1c6oa0` |
| public-b — 10.0.2.0/24, ru-central1-b | `e2l221u9a35bc4t56l1a` | `e2li3tfelbmmndd4bpoi` |
| private-a — 10.0.11.0/24, ru-central1-a | `e9bdkdtn4rvaafk62nud` | `e9buqubmor3n2ehv02aa` |
| private-b — 10.0.12.0/24, ru-central1-b | `e2l89e6e0i8qht5ck2q1` | `e2l5m07m0a901cjg9o7j` |

Public-подсети — для балансировщиков. Private-подсети — для нод k8s и функций, выход в интернет через NAT-шлюз `mp-nat-<env>`.

## Container Registry

| | dev | prod |
|---|---|---|
| Registry ID | `crp1qasoecq9g3dsjtoh` | `crpddur3f34iindjpq4q` |
| Адрес | `cr.yandex/crp1qasoecq9g3dsjtoh` | `cr.yandex/crpddur3f34iindjpq4q` |

Пуш образа локально:

```bash
yc container registry configure-docker
docker tag catalog:latest cr.yandex/crp1qasoecq9g3dsjtoh/catalog:<tag>
docker push cr.yandex/crp1qasoecq9g3dsjtoh/catalog:<tag>
```

## Сервисные аккаунты

| Аккаунт | Роли | dev | prod |
|---|---|---|---|
| `mp-k8s-cluster-<env>` | k8s.clusters.agent, vpc.publicAdmin | `aje48j9n7n01f9prpp8k` | `ajelrv7hjlkplbfgb665` |
| `mp-k8s-nodes-<env>` | container-registry.images.puller | `ajeu776ndsehkanmj0fn` | `ajelniem5p8egc5r7tbm` |
| `mp-functions-<env>` | ai.vision.user, storage.editor, vpc.user | `ajeqa5h84u6s8gde7mrn` | `aje2ddkk3vutqh2k2urn` |
| `mp-ci-<env>` | container-registry.images.pusher, k8s.cluster-api.editor | `aje3a7np4mv1lql44829` | `ajekc58afm2bc478a5t3` |

`sa-terraform` (`ajeaegsf8irm1agl614n`) создан вручную в `infra/bootstrap` и используется только для Terraform.

## Статус (2026-12-13)

- `terraform plan` для dev — без изменений, инфраструктура соответствует коду.
- Registry dev проверен: тестовый образ успешно запушен и скачан (затем удалён).
- Пуш из CI под `mp-ci-dev` ещё не проверялся — для этого нужен ключ SA в секретах GitHub.
