# Free models vs Gemini full - same concalls, same prompt


## HFCL Ltd Q2 FY27 (38,850 chars of transcript)

| model | ok | words | sections | figures not in transcript | unit slips | secs |
|---|---|---|---|---|---|---|
| gemini nvidia/nemotron-3-ultra-550b-a55b:free | True | 1426 | 13 | 4 | 0 |  |
| nvidia/nemotron-3-ultra-550b-a55b:free  | False |  |  |  |  | 0 |
| ~z-ai/glm-latest:free  | False |  |  |  |  | 0 |
| nvidia/nemotron-3.5-lightning:free  | False |  |  |  |  | 0 |
| nvidia/nemotron-3-ultra-550b-a55b  | True | 1429 | 12 | 1 | 0 | 162 |
| moonshotai/kimi-k3.1-pro  | False |  |  |  |  | 302 |
| z-ai/glm-5.3-flash  | True | 1656 | 12 | 2 | 0 | 272 |
| nvidia/nemotron-3-nano-omni-30b-a3b-reasoning  | True | 928 | 10 | 1 | 0 | 107 |

## Hindustan Foods Ltd Q2 FY27 (166,777 chars of transcript)

| model | ok | words | sections | figures not in transcript | unit slips | secs |
|---|---|---|---|---|---|---|
| gemini nvidia/nemotron-3-ultra-550b-a55b | True | 1684 | 11 | 1 | 0 |  |
| nvidia/nemotron-3-ultra-550b-a55b:free  | False |  |  |  |  | 0 |
| ~z-ai/glm-latest:free  | False |  |  |  |  | 0 |
| nvidia/nemotron-3.5-lightning:free  | False |  |  |  |  | 0 |
| nvidia/nemotron-3-ultra-550b-a55b  | True | 1611 | 12 | 0 | 0 | 133 |
| moonshotai/kimi-k3.1-pro  | False |  |  |  |  | 302 |
| z-ai/glm-5.3-flash  | False |  |  |  |  | 302 |
| nvidia/nemotron-3-nano-omni-30b-a3b-reasoning  | False |  |  |  |  | 173 |

## Chemplast Sanmar Ltd Q2 FY27 (44,559 chars of transcript)

| model | ok | words | sections | figures not in transcript | unit slips | secs |
|---|---|---|---|---|---|---|
| gemini nvidia/nemotron-3-ultra-550b-a55b | True | 1222 | 13 | 2 | 0 |  |
| nvidia/nemotron-3-ultra-550b-a55b:free  | False |  |  |  |  | 0 |
| ~z-ai/glm-latest:free  | False |  |  |  |  | 0 |
| nvidia/nemotron-3.5-lightning:free  | False |  |  |  |  | 0 |
| nvidia/nemotron-3-ultra-550b-a55b  | True | 1256 | 12 | 1 | 0 | 122 |
| moonshotai/kimi-k3.1-pro  | False |  |  |  |  | 302 |
| z-ai/glm-5.3-flash  | True | 1557 | 11 | 2 | 0 | 300 |
| nvidia/nemotron-3-nano-omni-30b-a3b-reasoning  | False |  |  |  |  | 146 |

## Fortis Healthcare Ltd Q2 FY27 (41,936 chars of transcript)

| model | ok | words | sections | figures not in transcript | unit slips | secs |
|---|---|---|---|---|---|---|
| gemini nvidia/nemotron-3-ultra-550b-a55b:free | True | 1269 | 13 | 3 | 0 |  |
| nvidia/nemotron-3-ultra-550b-a55b:free  | False |  |  |  |  | 0 |
| ~z-ai/glm-latest:free  | False |  |  |  |  | 0 |
| nvidia/nemotron-3.5-lightning:free  | False |  |  |  |  | 0 |
| nvidia/nemotron-3-ultra-550b-a55b  | True | 1092 | 12 | 2 | 0 | 144 |
| moonshotai/kimi-k3.1-pro  | False |  |  |  |  | 302 |
| z-ai/glm-5.3-flash  | True | 1425 | 12 | 1 | 0 | 288 |
| nvidia/nemotron-3-nano-omni-30b-a3b-reasoning  | True | 1266 | 13 | 3 | 0 | 83 |
