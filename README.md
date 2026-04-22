# Telegram Channel Fetcher

使用 `Telethon` 抓取指定 Telegram 频道消息，或监听多个频道的新消息并实时转发。

## 安装

```bash
pip install -r requirements.txt
```

## 准备 API 凭据

在 https://my.telegram.org 获取 `api_id` 和 `api_hash`，然后设置环境变量：

```bash
export TG_API_ID=123456
export TG_API_HASH=your_api_hash
```

## 使用示例

首次运行会要求你输入 Telegram 登录手机号和验证码，`--session` 会保存登录态。

```bash
python fetch_channel_messages.py \
  --channel durov \
  --limit 200 \
  --output durov.jsonl \
  --format jsonl
```

也可以输出为 CSV：

```bash
python fetch_channel_messages.py \
  --channel https://t.me/durov \
  --limit 200 \
  --output durov.csv \
  --format csv
```

实时转发新消息：

```bash
python fetch_channel_messages.py \
  --channel Odaily_Seer WuBlockchain \
  --forward-to your_target_chat \
  --live
```

转发前会经过 `fetch_channel_messages.py` 里的 `filter_message(...)`，你可以在里面补自己的筛选逻辑。

## 常用参数

- `--channel`: 一个或多个频道用户名、邀请链接或数值 ID
- `--limit`: 抓取条数
- `--output`: 输出文件路径
- `--format`: `jsonl` 或 `csv`
- `--session`: Telethon session 文件名
- `--min-id`: 仅抓取大于该消息 ID 的消息
- `--max-id`: 仅抓取小于等于该消息 ID 的消息
- `--reverse`: 在选定范围内按从旧到新抓取
- `--forward-to`: 实时转发模式下的目标聊天/频道
- `--live`: 启动实时监听并持续转发新消息

## 说明

- 历史抓取模式只接受一个 `--channel`
- 实时转发模式支持一次监听多个 `--channel`
- 自定义过滤逻辑请修改 `filter_message(message, source_name)`
