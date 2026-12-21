# Game Localization (게임 번역)

Claude Code와 Codex에서 쓰는 스킬입니다. 한 언어로 된 게임 글자를 뽑고, 번역하고, 합치고, 칸에 안 들어가는 글까지 찾아 줍니다.

번역은 에이전트가 하고, 꼼꼼해야 하는 일은 인터넷 없이 도는 스크립트 하나가 맡습니다.

- **뽑기**: 코드와 화면 파일에서 번역 키, 실행 중에 만들어지는 키, 번역되지 않는 박힌 글자를 찾습니다.
- **나누기**: 문맥, 인물 말투, 용어집, 길이 한도가 함께 든 작은 파일로 일을 나눕니다.
- **검사**: 빠진 번역, 원문이 바뀐 옛 번역, 자리표시자, 서식 태그, 복수형, 용어집, 남은 원문, 글꼴에 없는 글자, 넘침 등 25가지를 봅니다.
- **합치기**: 여러 명이 동시에 번역해도 됩니다. 그 사이 다른 사람이 손댄 글은 덮어쓰지 않습니다.
- **검수 목록**: 그 언어를 읽는 사람이 꼭 봐야 할 글만 짧게 뽑습니다.

키가 ID(`shop.buy`)든 원문 자체든 모두 됩니다. 평평한 JSON, 중첩 JSON, CSV, PO를 읽고, 다른 형식은 짧은 어댑터로 더할 수 있습니다. 유니티·고도·웹 게임용 시작 설정이 들어 있습니다.

Python 3.10 이상만 있으면 됩니다. 인터넷을 쓰지 않고, `--write`를 붙일 때만 파일을 바꿉니다.

## 설치

Claude Code:

```
/plugin marketplace add 4538cgy/game-localization
/plugin install game-localization@game-localization
```

Agent Skills를 읽는 에이전트(Claude Code, Codex, Cursor, Gemini CLI, GitHub Copilot 등) 어디서나:

```
npx skills add 4538cgy/game-localization
```

Gemini CLI:

```
gemini extensions install https://github.com/4538cgy/game-localization
```

Codex에서는 이 저장소를 플러그인 마켓으로 더한 뒤 `game-localization`을 설치하세요. `skills/game-localization` 폴더를 스킬 폴더에 복사해도 됩니다.

이렇게 시켜 보세요.

- "이 게임에 일본어를 넣어 줘. 용어집부터 정하자."
- "영어 원문을 고친 뒤로 낡은 번역이 어느 것인지 찾아 줘."
- "독일어에서 칸을 넘칠 글을 찾아 줘."

## 예제로 해 보기

`examples/lantern-harbor`는 새로 지어낸 등대 게임입니다. 영어·독일어·한국어는 다 되어 있고 일본어는 덜 되어 있습니다. 이 저장소 맨 위 폴더에서 아래를 실행하면 복사본으로 작업합니다.

```bash
cp -r examples/lantern-harbor /tmp/lantern-harbor
L10N="$PWD/skills/game-localization/scripts/l10n.py"
cd /tmp/lantern-harbor
python3 "$L10N" status
python3 "$L10N" extract
```

`status`에는 일본어에서 빠진 글 5개와 낡은 글 1개가 나옵니다. `extract`는 박힌 글자 하나와 실행 중에 만들어지는 키 하나를 찾습니다. 이제 일을 나누고, 준비된 번역을 합쳐 봅니다.

```bash
python3 "$L10N" chunk ja --write
cp answers/ja-001.out.json l10n-work/
python3 "$L10N" merge l10n-work/ja-001.out.json --write
```

아무것도 저장되지 않습니다. 번역이 `{cost}`를 `{コスト}`로 바꿔 놓았기 때문입니다. 고쳐서 다시 합칩니다.

```bash
python3 -c "import pathlib; p = pathlib.Path('l10n-work/ja-001.out.json'); p.write_text(p.read_text('utf-8').replace('{コスト}', '{cost}'), 'utf-8')"
python3 "$L10N" merge l10n-work/ja-001.out.json --write
python3 "$L10N" check
python3 "$L10N" review ja
```

6개가 저장되고, `check`는 오류 0개를 알리고, `review`는 스토어 문구·법률 문구·번역가 메모 하나를 보여 줍니다.

다른 예제는 `examples/broken`(일부러 넣은 실수 25개)과 `examples/formats`(중첩 JSON, 고도 CSV, PO, 한국어 원문 키, 직접 만든 형식)에 있습니다.

## 내 게임에 맞추기

`l10n.py init --preset unity-csharp`(또는 `godot`, `web`)로 시작해 `l10n.config.json`을 고칩니다. 표 경로와 언어, 글자를 불러오는 함수 이름, 용어집과 문맥 CSV, 말투, 글꼴, 언어별 규칙을 정할 수 있습니다. 자세한 설명은 영어 문서에 있습니다: [설정](skills/game-localization/references/config.md), [검사 목록](skills/game-localization/references/checks.md), [형식 더하기](skills/game-localization/references/adapters.md).

## 한계

- 글자 폭은 어림입니다. 글꼴 파일을 알려 주면 실제 글자 폭으로 재지만 자간·외곽선·자동 축소는 계산하지 않습니다. 정말 들어가는지는 실제 화면에서만 알 수 있습니다.
- 자동 검사는 뜻과 말맛을 판단하지 못합니다. 그 언어를 쓰는 사람이 꼭 읽어 봐야 합니다.
- 아랍어처럼 오른쪽에서 왼쪽으로 쓰는 언어는 글 내용만 검사합니다. 글자 이어짐, 방향, 좌우가 뒤집힌 화면은 보지 못합니다. 태국어처럼 띄어쓰기가 없는 언어는 줄바꿈 어림이 잘 맞지 않습니다.
- 코드 읽기는 간단한 방식이라 컴파일러만큼 정확하지 않습니다. 영어 한 단어는 변수 이름과 구별하지 못하므로 `pseudo` 명령으로 게임에서 눈으로 확인하세요.
- 유니티의 문자열 표 에셋은 직접 읽지 못하니 CSV로 내보내야 합니다. 고도 CSV의 복수형 줄은 그대로 두지만 검사하지 않습니다.

macOS의 Python 3.11과 3.15에서 돌려 봤습니다. Windows와 Linux는 시험하지 않았습니다. 유니티와 고도를 실제로 켜지는 않았고 텍스트 파일로만 시험했습니다.

[MIT 라이선스](LICENSE)입니다. 자료 출처는 [NOTICE.md](NOTICE.md)에 있습니다.
