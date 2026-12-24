# OverField 한국어 패치 v0.5

중국어 Windows 클라이언트 **OverField** 를 위한 네이티브 한국어 로컬라이제이션입니다.
이 패치는 게임의 YooAsset 매니페스트가 가리키는 경로에 번들 내용을 직접 덮어쓰므로
XUnity, BepInEx, 번역 오버레이가 필요 없습니다.

## v0.5 변경 사항

- `payload.json` 의 `patch_version` 을 `v0.5` 로, 번들 430개, 리비전
  `2026-12-04-03-00-00`.
- 한국어: `思源宋体-Heavy SDF`(path_id -7864031068147384616, 정적 419자, 한글 0자) 와
  menutask UI 번들 내부의 `LiberationSans SDF` 에 한글을 그릴 수 있는 폴백
  (`2_SourceHanSansSC-Medium SDF 1`, 동적, 소스 TTF 에 한글 음절 11172자) 을 추가했습니다.
  빈 사각형으로 보이던 한국어 라벨 562개가 이제 제대로 그려집니다. 전체 번들 검사 결과
  사용 가능한 글리프가 없는 라벨은 0개입니다.
- `String/` 에 시트에서 다시 생성한 카테고리별 번역 JSON(48탭, 155637행),
  `sheet/OverField-Translation-Master.xlsx` 에 마스터 워크북을 함께 넣었습니다.
- `payload.json` 에서 빠진 고아 번들 파일을 `bundles/` 에서 제거했습니다.

## 인플레이스 설치

`install.py` 는 현재 매니페스트가 실제로 찾는 위치(플랫 `StreamingAssets` 우선, 다음
`__info` 가 일치하는 `CacheFiles`)의 번들 내용을 덮어씁니다. 매니페스트, `.hash`,
버전 포인터는 전혀 수정하지 않으므로 런처의 리소스 검증은 항상 원본 3종 세트를 봅니다.

처음 덮어쓰기 전에 대상 파일(과 캐시 `__info`)을 SHA-256 과 함께
`PatchBackups\unmodified` 로 복사합니다. `--restore` 로 원래 중국어 클라이언트를
되돌릴 수 있습니다.

## 포함 내용

- 번들 430개: `bundles/`, `payload.json` 에 `name` / `file` / `sha256` / `size` 로 등재.
- `install.py`(표준 라이브러리만, Python 3.10 이상), `install.cmd`, `manifest.py`.
- `String/` 탭별 번역 JSON 과 `sheet/OverField-Translation-Master.xlsx`.

## 호환성

| 항목 | 지원 값 |
| --- | --- |
| 플랫폼 | Windows PC |
| 클라이언트 | 중국어 클라이언트, 프로그램 빌드 `2026-10-21-14-05-50` |
| YooAsset 리비전 | `2026-12-04-03-00-00` (이전 2026-11-25 도 가능) |
| 매니페스트 형식 | YooAsset `2.0.0` |
| 설치 관리자 | Python 3.10 이상, 외부 패키지 없음 |

## 확인 및 설치

    python install.py --game "C:\path\to\OverField" --check
    python install.py --game "C:\path\to\OverField" --human --check

`--check` 는 읽기 전용이며 파일을 쓰지 않습니다. `--apply` 가 보호된 인플레이스 쓰기를
수행하고, `--restore <backup dir>` 이 원본 파일을 되돌립니다.

`install.cmd` 도 같은 과정을 감쌉니다. OverField 를 종료한 뒤 게임 폴더를 `install.cmd`
에 끌어다 놓고 메뉴 1(설치) / 2(복원) / 3(종료) 을 고르세요.
