# PHRアプリ 分析ドメイン知識

## PHRアプリとは
Personal Health Record（個人健康記録）アプリ。
ユーザーが歩数・血圧・食事・体重などを記録・管理できるアプリ。

## データの背景
- 対象: 企業の健康保険組合に加入する従業員
- プラットフォーム: platform_analytics（BigQuery）
- 分析目的: アプリ利用が健診結果の改善に寄与しているかの効果検証

## 解釈上の注意点
- アプリを使う人は元々健康意識が高い傾向がある（セレクションバイアス）
- 健診結果は年1回のスナップショット。季節変動の影響がある
- group_categoryやregion_nameでセグメントが異なる可能性がある

## 分析結果を伝える際の表現ルール
- OK: 「〜との相関が見られました」「〜の傾向があります」
- NG: 「〜が原因で改善しました」「効果が証明されました」

## interaction_stream の event_category について
- 現時点では "visit"（来訪）を仮定値として使用
- 実値が判明したら config/data_sources.yaml の filter.event_category を更新するだけでよい
- コードの変更は不要

## health_checkup テーブルの移行について
- 現時点は CSV ファイルで管理
- BigQuery にテーブル化されたら config/data_sources.yaml の source: csv を bigquery に変更するだけでよい
- コードの変更は不要
