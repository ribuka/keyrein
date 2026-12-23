# keyrein の開発に参加する

- このリポジトリは、[Keyhac 2](https://github.com/crftwr/keyhac) から派生した keyrein のもの。keyrein の不具合や要望は、Keyhac ではなくこのリポジトリの Issue に書く。
- セキュリティの問題は、公開の Issue に書かず [SECURITY.md](SECURITY.md) の手順で知らせる。
- やりたいことが `config.py` で書けないか、先に[設定の説明](docs/configuration.ja.md)を見る。

## 開発の始め方

```powershell
# 依存パッケージを入れる
uv sync

# 確認する
uv run -m ruff check .
uv run -m ty check
uv run -m pytest -m "not slow" --tb=short -q
```

- コードの決まりは [AGENTS.md](AGENTS.md) にある。AI エージェント向けに書いてあるが、人にも同じ決まりを当てはめる。
- Keyhac 由来のコードを変えるときは、[Keyhac との関係](docs/spec/upstream.md)を読む。
- 変更は MIT ライセンスで公開される。
