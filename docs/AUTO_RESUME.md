# Codex 자동 재개 (선택 설치)

이 기능은 **로컬 Codex CLI에서 명시적으로 등록한 작업만** 처리합니다. ChatGPT 웹/모바일 대화나 다른 Codex 작업을 무단으로 재개하지 않으며 계정 한도 조회/우회, 계정 변경, API 키 발급을 하지 않습니다.

## PC 준비

Python 3.10 이상, 로그인 및 사용 가능한 Codex CLI, Git 프로젝트가 필요합니다. PC에서 HOME을 업데이트한 뒤 PowerShell로 다음을 실행하세요.

```powershell
python scripts/resume_queue.py --help
python -m unittest discover -s tests -v
powershell -File install-resume-task.ps1
powershell -File install-resume-task.ps1 -Enable
```

마지막 명령만 현재 로그인 사용자 권한으로 시간당 1회 Windows 작업을 등록합니다. 기존 작업을 덮어쓰지 않습니다. Python/Codex가 예약 작업의 PATH에서도 실행되는지 검증해야 합니다. PC가 꺼져 있거나 로그아웃하면 재개를 보장하지 않습니다. Linux/macOS는 수동 tick을 사용하거나 직접 스케줄러를 설정하세요.

## 작업 등록 및 확인

원래 업무 지시를 UTF-8 텍스트 파일로 로컬에 저장합니다. 업무 지시/세션 ID를 공개 저장소에 올리지 마세요.

```powershell
python scripts/resume_queue.py enqueue "C:\path\to\project" "$HOME\task.txt"
# 이전 CLI 세션의 정확한 UUID를 알 때만 아래 방법 사용 (위 명령 대신)
python scripts/resume_queue.py enqueue "C:\path\to\project" "$HOME\task.txt" --session 11111111-2222-4333-8444-555555555555
python scripts/resume_queue.py tick
python scripts/resume_queue.py status
```

- 상태와 원래 프롬프트는 사용자 홈의 `.codex-resume/queue.sqlite3`에만 저장합니다. 원문 로그는 별도 저장하지 않습니다. 기존 Codex 세션은 Codex의 평소 저장 정책을 따릅니다. 민감정보를 넣지 말고 DB를 공유/동기화하지 마세요.
- CLI의 구조화된 명시적 사용량/속도 제한 오류에만, 정확한 기존 세션 ID로 1시간부터 최대 24시간 간격으로 최대 8회 실행합니다. 오류에 retry_after_seconds가 있으면 그 시간보다 먼저 재시도하지 않습니다. 서버 리셋 시간은 조회하거나 추정하지 않습니다.
- 인증·요금 오류, 모르는 오류, 세션 불명, 재시도 상한은 review로 전환합니다. CLI 버전별 이벤트 형식이 다르면 자동 재시도하지 않을 수 있습니다.
- turn_completed는 CLI 응답 턴 종료일 뿐 업무 자체의 성공을 보장하지 않습니다. 실제 변경/테스트/차단 여부는 세션과 STATE.md에서 확인합니다.
- 기존 세션을 재개하기 전 프로젝트 경로, Git 상태, 체크포인트 확인을 지시합니다. workspace-write 권한을 요청하며 승인/샌드박스 우회 옵션을 사용하지 않습니다. 외부 전송, 결제 등 반복 불가한 작업은 큐에 등록하지 마세요.
- 큐는 한 DB에 한 작업만 실행합니다. 비정상 종료로 running이 남으면 자동 재실행하지 않습니다. 모든 이전 Codex 프로세스가 종료됐고 중복 부작용이 없음을 사람이 확인한 후에만 다음 명령을 사용합니다. 이후 기존 세션 ID로 새 작업을 직접 등록할 수 있습니다.

```powershell
python scripts/resume_queue.py mark-review JOB_ID --confirm-stopped
python scripts/resume_queue.py cancel JOB_ID
Disable-ScheduledTask -TaskName HOME-Codex-Resume
```

cancel은 대기/등록 작업만 취소합니다. 이미 실행 중인 프로세스를 중단하지 않습니다. 예약 작업 비활성화 또한 실행 중인 프로세스를 종료하지 않습니다.
