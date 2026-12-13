# Riron 機能地図（FEATURE-MAP）

作成日: 2026-12-14。対象は第1段の現行コード。値は現行コード・同梱データ・テスト・このレーンで実行したコマンドから確認したものだけを書く。人間の操作時間や実音声装置の値は測れていないものを「未確認」と明記する。

## 1. 機能一覧

| 機能 | UI / CLI / API での到達方法 | 操作対象の識別子 | 備考（上限・既定値） |
|---|---|---|---|
| アプリ起動 | `python3 -m riron.app`、またはインストール済みスクリプト `riron`。既存プロジェクトを位置引数で開ける | `riron.app:main`、`RironApp` | 既定言語は日本語。`--lang` は `available_languages()` が返す `en` / `ja` |
| 起動確認 | `python3 -m riron.app --smoke`（display が必要。ヘッドレス Linux では `xvfb-run` を併用） | `--smoke`、`startup-ok` | UI を生成して終了する確認入口。実再生は確認しない |
| 言語切替 | 起動時に `--lang en` または `--lang ja` | `Translator`、`load_language()` | 文字列は `riron/data/i18n/ja.json` と `riron/data/i18n/en.json`。各39キー |
| 新規プロジェクト | ツールバー「新規」 | `RironApp.new_project`、`Project` | 初期プロジェクトは `Untitled`、120 BPM、4/4、C major。「コード」（`additive_keys`）と「旋律」（`soft_triangle`）の2トラック |
| プロジェクトを開く | ツールバー「開く」、または起動引数 | `RironApp.open_project_dialog`、`RironApp.open_project`、`Project.load` | `.riron.json` / `.json` を選択。読み込み時に修復した値は警告表示 |
| プロジェクト保存 | ツールバー「保存」、Ctrl+S | `RironApp.save_project`、`Project.save` | 形式は JSON。`file_format` は `riron-project`、`file_version` は 1 |
| 名前を付けて保存 | ツールバー「名前を付けて保存」 | `RironApp.save_project_as` | 既定拡張子 `.riron.json` |
| トラック追加・選択 | 設定行のトラック選択と「+」 | `RironApp.add_track`、`RironApp.on_track_changed`、`Project.add_track` | UI 側にトラック数上限の明示定数は無し。MIDI読込側は SMF トラック数 1–512 |
| 音源選択 | 設定行の「音源」コンボボックス | `RironApp.apply_track_settings`、`INSTRUMENTS` | 7種: `subtractive_saw`、`soft_triangle`、`fm_bell`、`additive_keys`、`sine_bass`、`synth_kick`、`noise_hat`。全て合成パラメータで録音サンプルは無し |
| テンポ設定 | 設定行の「テンポ」スピンボックス | `RironApp.apply_project_settings`、`Project.tempo` | UI と読込修復の実効範囲は 20–400 BPM。既定 120 |
| 調設定 | 設定行の「調」コンボボックス | `RironApp.apply_project_settings`、`Project.key_tonic`、`Project.key_mode` | UI の主音: C、C#、D、Eb、E、F、F#、G、Ab、A、Bb、B。モードは `major` / `minor` |
| 拍子設定 | 設定行の分子スピンボックスと分母コンボボックス | `RironApp.apply_project_settings`、`Project.time_signature` | 分子 1–32、分母 1/2/4/8/16。範囲外は読込時に 4/4 へ修復 |
| ピアノロールでノート追加 | ピアノロールを左クリック | `PianoRoll.on_press`、`Track.add_note`、`Note` | 既定長は1拍。表示・編集範囲は MIDI pitch 36–96。スナップ `SNAP` は 0.25拍 |
| ノート選択・移動 | ノートを左クリック／ドラッグ | `PianoRoll.hit_test`、`PianoRoll.on_drag` | 移動は選択トラック内。ピッチと開始位置を変更 |
| ノート伸縮 | ノート右端をドラッグ | `PianoRoll.hit_test`、`PianoRoll.on_drag` | 右端から6px以内が `resize` モード |
| ノート削除 | ノートを右クリック、または Delete | `PianoRoll.on_right_click`、`PianoRoll.delete_selected`、`Track.delete_note` | 削除前に undo checkpoint を取る |
| ノート複製 | Ctrl+D | `PianoRoll.duplicate_selected`、`Track.duplicate_note` | 複製は元ノートの終端に同じ長さで置かれる |
| 取り消し・やり直し | ツールバー「取り消し」「やり直し」、Ctrl+Z / Ctrl+Y | `RironApp.undo_action`、`RironApp.redo_action`、`UndoStack` | `UndoStack` の履歴上限は100 |
| 再生 | ツールバー「再生」 | `RironApp.play`、`StreamPlayer` | sounddevice / PortAudio と出力装置が必要。開始時にプロジェクト全体を事前合成する |
| 停止 | ツールバー「停止」 | `RironApp.stop`、`StreamPlayer.stop` | 再生ストリームを停止して破棄 |
| ループ再生 | ツールバー「ループ」チェック | `RironApp.play`、`StreamPlayer(loop=True)` | ループ時は PCM を巻き戻してコピー |
| コード進行の提案表示 | 右側パネル「コード進行の提案（全て理由つき）」 | `RironApp.refresh_suggestions`、`suggest_next_chords` | 既定で最大8候補。各候補は `roman`、`function`、`reason`、`rule_id`、`source` を持つ |
| 提案の理由表示 | 提案リストの候補を選択 | `RironApp.update_suggestion_reason` | 理由、規則ID、出所を表示。理由の無い候補データ構造は無し |
| 提案をコード進行へ配置 | 「提案を置く」ボタン | `RironApp.place_selected_suggestion`、`roman_chord_midi_notes` | 未使用の最初の小節へ配置し、最初のトラックに3音の和音ノートを追加。UI では octave=4、velocity=72 |
| 理論パック切替 | 理論パックのコンボボックス | `RironApp.on_pack_changed`、`TheoryPack` | 同梱パックは `riron.core-theory`。公式／外部の表示と `scope_note` を出す |
| 外部理論パック追加 | 理論パック行の「+」から JSON を選択 | `RironApp.add_theory_pack`、`load_packs`、`TheoryPack.from_file` | 外部パックは宣言内容に関わらず `official=False` として扱う。`pack_id` 重複は拒否 |
| 理論ライブラリ | 「理論ライブラリ」ボタン | `RironApp.open_theory_library`、`search_theory`、`categories` | 検索語は id・分類・題名・出典区分・説明・facts から部分一致。公式パックは26項目、7分類 |
| MIDI読込 | ツールバー「MIDI読込」 | `RironApp.import_midi_dialog`、`read_midi` | SMF type 0/1、PPQタイムベースのみ。SMPTE と type 2 は拒否 |
| MIDI書出 | ツールバー「MIDI書出」 | `RironApp.export_midi_dialog`、`write_midi` | SMF type 1、PPQ `TPQ` = 480。ノート・テンポ・拍子・調号を書く |
| WAV書出 | ツールバー「WAV書出」 | `RironApp.export_wav_dialog`、`write_wav` | 既定 44,100Hz、2ch、16bit PCM。再生・書出は600秒上限 |
| 成功シナリオ自動再現 | `python3 -m riron.cli scenario --outdir out/scenario` | `riron.cli:main`、`run_scenario`、`build_demo_project` | I→IV→V→I、27ノートのプロジェクトを作り、再生相当・WAV・MIDI・保存往復を検査 |
| 遅延・合成性能測定 | `python3 -m riron.cli measure [project]` | `measure`、`measure_synthesis_performance`、`measure_output_latency` | 実出力装置が無ければ `offline-measurement` と `device_error` を返す |
| CLI から WAV/MIDI書出 | `python3 -m riron.cli export PROJECT --outdir out/export` | `riron.cli:main`、`write_wav`、`write_midi` | インストール済みスクリプト名は `riron-cli` |
| 破損プロジェクト修復 | 「開く」で対象ファイルを読む、または `Project.load` | `Project.from_dict`、`Note.normalized` | 修復可能な範囲外値は直し、警告を返す。JSON の NaN/Infinity は拒否 |
| オフライン合成・ミックス | UI の再生/WAV書出、CLI、または API から | `render_project_segment`、`render_project`、`write_wav` | 決定的な float32 stereo 合成。ミックスは `tanh` による soft saturation |
| 自動再生検証 | テストまたは成功シナリオから | `NullPlayer`、`NullPlayer.step` | 実音声を出さず、再生と同じ固定ブロック PCM 経路を進める検証用トランスポート |

## 2. 核の流れ（最初の成功まで）

仕様上の「最初の成功」は、初回起動から10分以内に、理論提案からコード進行を4小節置き、旋律を置いて、再生し、WAVに書き出すこと（`docs/SPEC.md` §6）。

### 人間の UI 操作（設計上の値）

数え方: 1つの意味操作を1と数える。コンボボックス選択は1操作、ドラッグは1操作、ファイルダイアログ確定は1操作。誤操作・undo・ファイル名入力は含めない。初期プロジェクトが既に 120 BPM・4/4・C major で、「コード」「旋律」トラックを持つ前提。

| 段 | 操作 | 識別子 | 設計上の操作数 |
|---|---|---|---:|
| 起動 | `python3 -m riron.app` を起動 | `riron.app:main` | 1 |
| コード進行 | 「提案を置く」を4回押す。既定選択順で I→IV→V→I | `RironApp.place_selected_suggestion`、`suggest_next_chords` | 4 |
| 旋律トラック選択 | トラックコンボボックスで「旋律」を選ぶ | `RironApp.on_track_changed` | 1 |
| 旋律入力 | デモ旋律と同じ15音を置く。左クリック15回。1拍以外の12音は右端ドラッグで長さを変える | `PianoRoll.on_press`、`PianoRoll.on_drag` | 27 |
| 再生 | 「再生」を押す | `RironApp.play` | 1 |
| WAV書出 | 「WAV書出」を押し、保存ダイアログを確定する | `RironApp.export_wav_dialog`、`write_wav` | 2 |
| 合計 | 起動を含む | — | **36** |
| 合計 | 起動後の操作だけ | — | **35** |

この操作数はコードから数えた設計上の最小構成であり、人間の被験者で実測した値ではない。人間が10分以内に完了できるかは **未確認**。

### 自動成功シナリオ（このレーンでの実測）

実行日: 2026-12-14。コマンド: `python3 -m riron.cli scenario --outdir /tmp/riron-feature-map-measure/scenario`。利用者操作としては1コマンドだが、内部では `build_demo_project` が進行選択・27ノート・WAV/MIDI/プロジェクト往復を自動実行する。

| 項目 | 実測値 | 識別子 |
|---|---:|---|
| 経過時間 | 0.224829133秒 | `run_scenario` |
| コード進行 | I → IV → V → I | `choose_progression` |
| 規則ID | `rule.start-tonic-major`、`rule.tonic-to-subdominant`、`rule.subdominant-to-dominant`、`rule.dominant-resolves-tonic` | `suggestion_audit` |
| プロジェクト往復ノート数 | 27 | `Project.load` |
| MIDI往復ノート数 | 27 | `read_midi` |
| 自動再生ブロック数 | 1483 | `NullPlayer.step` |
| 自動再生ピーク | 0.24662961065769196 | `NullPlayer` |
| WAV | 44,100Hz、2ch、16bit、379,260フレーム、8.6秒 | `write_wav` |

同じ生成プロジェクトに対する性能測定コマンド `python3 -m riron.cli measure /tmp/riron-feature-map-measure/scenario/success-scenario.riron.json` の実測:

| 項目 | 実測値 |
|---|---:|
| プリレンダ | 127.48693ms |
| コールバック相当コピー平均 | 0.0012036583333333334ms |
| コールバック相当コピー最大 | 0.014351ms |
| 1ブロック時間 | 5.804988662131519ms（256フレーム / 44,100Hz） |
| オフライン推定遅延 | 5.819339662131519ms |
| 実出力装置遅延 | **未確認**。この環境では `sounddevice unavailable: No module named 'sounddevice'` |

## 3. 上限と定数

| 対象 | 値 | 識別子 / 根拠 | 備考 |
|---|---:|---|---|
| Python | 3.10以上 | `pyproject.toml` の `requires-python` | 依存は `numpy==1.26.4`、`sounddevice==0.4.7` |
| プロジェクト形式 | `riron-project` version 1 | `FILE_FORMAT`、`FILE_VERSION` | JSON。実行形式やオブジェクト復活機構ではない |
| プロジェクトファイル上限 | 32MiB（33,554,432 bytes） | `MAX_PROJECT_BYTES` | 超過時は読込拒否 |
| ノート数上限 | 200,000 / トラック | `MAX_NOTES`、`Track.from_dict` | 超過分は末尾を除外して警告 |
| MIDIファイル上限 | 32MiB（33,554,432 bytes） | `MAX_MIDI_BYTES` | 超過時は読込拒否 |
| MIDIイベント数上限 | 500,000 / トラック | `MAX_EVENTS` | 超過時は `MIDIError` |
| MIDIトラック数 | 1–512 | `read_midi` | 範囲外は `MIDIError` |
| MIDIタイムベース | PPQのみ。書出は480 TPQ | `TPQ`、`read_midi` | SMPTEとSMF type 2は拒否。プログラムチェンジ・CC・ピッチベンドは読み飛ばし、保持しない |
| 理論パック上限 | 8MiB（8,388,608 bytes） | `MAX_THEORY_PACK_BYTES` | 超過時は `TheoryPackError` |
| 理論項目数上限 | 5,000 | `MAX_ENTRIES` | 同梱公式パックは26項目 |
| 進行規則数上限 | 1,000 | `MAX_RULES` | 同梱公式パックは8規則 |
| 提案候補数 | 既定8 | `suggest_next_chords(limit=8)`、`RironApp.refresh_suggestions` | 重複候補は roman 単位で除外 |
| 音階 | `major` / `minor` | `TheoryPack.scales` | 長音階と自然短音階。旋法などはライブラリ知識のみ |
| 度数和音 | 長調7個、短調7個 | `degree_map` | 長調: I、ii、iii、IV、V、vi、vii°。短調: i、ii°、III、iv、v、VI、VII |
| 和音構成 | 3音 | `chord_quality_offsets` | major/minor/diminished/augmented 各3オフセット。第1段の提案は三和音 |
| ノート pitch | 0–127 | `Note.normalized` | UI の表示・入力は36–96（`PITCH_LOW`、`PITCH_HIGH`） |
| ノート velocity | 1–127 | `Note.normalized` | 既定 96。UI の和音配置は72、デモ旋律は96 |
| ノート開始 | 0拍以上 | `Note.normalized` | 負数は0へ修復 |
| ノート長 | 最低0.01拍 | `Note.normalized` | 0以下は0.01へ修復 |
| トラック gain | 0.0–2.0 | `Track.to_dict` | 既定0.8。第1段 UI には mixer 操作面が無い |
| トラック pan | -1.0–1.0 | `Track.to_dict` | 既定0.0。第1段 UI には mixer 操作面が無い |
| コード位置 bar | 0–1,000,000 | `ChordEvent.from_dict` | 範囲外はクランプ |
| 再生・WAV書出長 | 600秒以下 | `MAX_RENDER_SECONDS` | 超過時は `ValueError` |
| WAV | 44,100Hz、2ch、16bit | `write_wav` | sample rate は API 引数で変えられるが UI/CLI の既定は44,100 |
| 合成テーブル | 2048サンプル | `TABLE_SIZE` | 波形テーブルキャッシュに使用 |
| 再生ブロック | 256フレーム | `StreamPlayer`、`NullPlayer`、`measure_synthesis_performance` | 既定値。1ブロックは44,100Hzで約5.80499ms |
| undo履歴 | 100 | `UndoStack(limit=100)` | 古い履歴は捨てる |
| UIピアノロール寸法 | 行高13px、1拍34px、左余白54px、上余白26px | `ROW_H`、`BEAT_W`、`LEFT_PAD`、`TOP_PAD` | ウィンドウ初期サイズ1280x780、最小980x620 |
| スナップ | 0.25拍 | `SNAP` | 16分音符相当（4/4の場合） |

看板と実効が違う主な点:

- 製品目標は「本格DAW寄り」だが、現行コードは第1段。オーディオ録音、ミキサー UI、エフェクト、オートメーション、理論エンジンの旋律組立・和声づけ・理論チェックは未実装。
- 理論知識としては26項目を持つが、自動進行提案は長調・自然短調の機能進行に限定される。
- MIDIは読み書きできるが、音色変更・コントロールチェンジ・ピッチベンドは保持しない。
- `Track.gain` と `Track.pan` はプロジェクトデータと合成にはあるが、第1段 UI からは操作できない。
- 実音声装置での遅延は、このレーンの環境では sounddevice / PortAudio が使えず未確認。WAV書出と `NullPlayer` による固定ブロック検証は動作した。

## 4. 確かめ方

この地図の数字を再測定・再確認する手順。

1. テスト全走:
   ```sh
   python3 -m unittest discover -s tests -v
   ```
2. 成功シナリオ再測定:
   ```sh
   rm -rf out/scenario
   python3 -m riron.cli scenario --outdir out/scenario
   ```
   出力 JSON の `elapsed_seconds`、`progression`、`project_roundtrip_notes`、`midi_roundtrip_notes`、`playback.blocks`、`playback.peak`、`wav_read_back` を比較する。
3. 性能再測定:
   ```sh
   python3 -m riron.cli measure out/scenario/success-scenario.riron.json
   ```
   `prerender_ms`、`callback_mean_ms`、`callback_max_ms`、`estimated_output_latency_ms`、`device_error` を見る。実出力装置がある環境では `reported_output_latency_ms` も確認する。
4. UI 起動確認:
   ```sh
   python3 -m riron.app --smoke
   # display が無い Linux では:
   xvfb-run -a python3 -m riron.app --smoke
   ```
5. UI 操作数の再確認: 「提案を置く」4回、旋律トラック選択1回、ノート左クリック15回、右端リサイズ12回、再生1回、WAV書出と保存確定2回を手順どおり数える。識別子は `RironApp.place_selected_suggestion`、`PianoRoll.on_press`、`PianoRoll.on_drag`、`RironApp.play`、`RironApp.export_wav_dialog`。
6. 識別子の実在確認:
   ```sh
   rg -n 'RironApp|PianoRoll|UndoStack|suggest_next_chords|roman_chord_midi_notes|search_theory|load_packs|Project|Track|Note|ChordEvent|write_midi|read_midi|write_wav|render_project|StreamPlayer|NullPlayer|measure_synthesis_performance|measure_output_latency' riron tests
   rg -n 'MAX_PROJECT_BYTES|MAX_NOTES|MAX_MIDI_BYTES|MAX_EVENTS|MAX_THEORY_PACK_BYTES|MAX_ENTRIES|MAX_RULES|MAX_RENDER_SECONDS|TABLE_SIZE|TPQ|PITCH_LOW|PITCH_HIGH|SNAP|INSTRUMENTS|FILE_FORMAT|FILE_VERSION' riron
   ```
7. 理論パック件数の再確認:
   ```sh
   python3 - <<'PY'
   import json
   from pathlib import Path
   p = json.loads(Path('riron/data/theory/core.json').read_text(encoding='utf-8'))
   print('entries', len(p['entries']))
   print('transition_rules', len(p['transition_rules']))
   print('scales', sorted(p['scales']))
   print('categories', sorted({e['category'] for e in p['entries']}))
   PY
   ```
8. ファイル追加によるテスト不変条件の確認（この地図を追加する前に実施した確認）:
   ```sh
   rg -n 'FEATURE-MAP|glob|listdir|iterdir|os\.walk|exists\(|is_file\(|readdir' tests riron docs README.md pyproject.toml
   ```
   現行テストには、リポジトリルートのファイル一覧や `FEATURE-MAP.md` の存在・不在を固定する不変条件は見つからなかった。
