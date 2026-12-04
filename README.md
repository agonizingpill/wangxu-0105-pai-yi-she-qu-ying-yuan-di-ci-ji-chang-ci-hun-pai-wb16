# 排忆 · 社区影院低刺激场次混排

芦苇社区影院有两个可无台阶进入的放映厅和一间楼梯厅。志愿排片员过去靠自填安静标签混排，临时改档会覆盖已经放出的场次、节目授权可能收回、音量和字幕真实试映也会过期。本服务将观众主动选择、目前公布的场次、放映授权和试映见证合成可撤的低刺激场次单。影片和实验数据均为虚构。

| 身份 | 操作 |
|---|---|
| admin | 发放或撤许可、批准更版、签名单 |
| operator | 试映复查、分组偏好、候选与反馈 |
| viewer | 读已公布节目和授权名单 |

1. 下午预约仍使用已发布 1 版的 FOG-18、PINE-19 和 WATER-20。
2. REED-GUEST 明确要求字幕、无闪和有坡道，同时限定音量及照度。
3. 测试人员登记试映的分贝、亮度与字幕，剪掉未达承诺候选。
4. 桌面把自然和书信类混排，各保留优先版本。
5. FOG-18 的二版改档暂不发出，原建议保持可签。
6. 场次授权收回后，仅该片从用户名单即时撤除，原纸单仍可追溯。
7. 记录观众选择，将反馈加入该观众的主题平滑统计。
8. 分贝仪失准按仪器与失准时段追溯读数，迟到补报与晚录读数同判；受影响场次退出推荐，合格复测凭新读数再排，已签条目只撤受影响者且复测不恢复。

## 使用

```sh
python3 -m app demo
python3 -m unittest discover -s tests -q
python3 -m app seed
python3 -m app call public-calendar --role viewer --body '{"as_of":17500}'
cp .env.example .env
docker compose up -d --build --wait
```

网关通过 `POST /session` 收 `role` 和 `password`，演示密码为 `admin-demo`、`operator-demo`、`viewer-demo`。以令牌通过 `POST /commands/<command>` 执行操作。 `GET /health` 查服务，`python3 -m app commands --role operator` 列命令。

全部模块用 Python 3.11.2 标准库。SQLite 保存排片版本、试映、观众同意、名单与反馈。参见 [放映流程](docs/screening-revisions.md)、[混排解释](docs/quiet-ranking.md)、[名单回收](docs/shortlist-lifecycle.md) 与 [分贝仪失准追溯](docs/meter-faults.md)。MIT License。
