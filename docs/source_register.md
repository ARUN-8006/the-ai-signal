# Source Register — The AI Signal

**Last reviewed:** 2026-11-24

This register distinguishes code configuration from verified live access.
A configured endpoint is not proof of current availability, source approval
or successful collection during the latest run.

| Vertical | Source | Access method / configured endpoint | Implementation status | Verification notes |
|---|---|---|---|---|
| Research | arXiv | Atom API: `https://export.arxiv.org/api/query` | Implemented | Collector filters configured AI/ML categories. GitHub links are not guaranteed by arXiv metadata. |
| Startups | AI Market Watch AI Startup Dataset | GitHub CSV: `https://raw.githubusercontent.com/runsmlee/ai-startup-dataset/main/ai-startups.csv` | Implemented | Code records attribution to AI Market Watch and CC BY 4.0. Required dataset fields are validated. |
| Products | HARPd AI products dataset | GitHub JSON: `https://raw.githubusercontent.com/harpd-dev/harpd-ai-datasets/main/data/products/products.json` | Implemented | Code records CC BY 4.0 attribution. Current availability requires live verification. |
| Products | TIORAI AI tools dataset | GitHub JSON: `https://raw.githubusercontent.com/tioraicom/ai-tools-dataset/main/data/ai-tools.json` | Implemented | Code records CC BY 4.0 attribution. Current availability requires live verification. |
| News | OpenAI | `https://openai.com/news/rss.xml` | Implemented | RSS collection and publication-date filtering. |
| News | Google DeepMind | `https://deepmind.google/blog/rss.xml` | Implemented | RSS collection and publication-date filtering. |
| News | TechCrunch AI | `https://techcrunch.com/category/artificial-intelligence/feed/` | Implemented | RSS collection and publication-date filtering. |
| News | The Verge AI | `https://www.theverge.com/rss/ai-artificial-intelligence/index.xml` | Implemented | RSS collection and publication-date filtering. |
| News | MIT Technology Review AI | `https://www.technologyreview.com/topic/artificial-intelligence/feed/` | Implemented | RSS collection and publication-date filtering. |
| Jobs | Anthropic | Greenhouse: `https://boards-api.greenhouse.io/v1/boards/anthropic/jobs?content=true` | Implemented | Configured endpoint; live availability not implied. |
| Jobs | Scale AI | Greenhouse: `https://boards-api.greenhouse.io/v1/boards/scaleai/jobs` | Implemented | Configured endpoint; live availability not implied. |
| Jobs | Mistral AI | Ashby: `https://api.ashbyhq.com/posting-api/job-board/mistral.ai` | Implemented | Configured endpoint; live availability not implied. |
| Jobs | Perplexity | Ashby: `https://api.ashbyhq.com/posting-api/job-board/perplexity` | Implemented | Configured endpoint; live availability not implied. |
| Jobs | Cohere Health | Greenhouse: `https://boards-api.greenhouse.io/v1/boards/coherehealth/jobs` | Implemented | This is the Cohere Health board; do not label it as Cohere AI. |
| Jobs | OpenAI | Ashby: `https://api.ashbyhq.com/posting-api/job-board/openai` | Implemented | Configured endpoint; live availability not implied. |
| Jobs | xAI | Greenhouse: `https://boards-api.greenhouse.io/v1/boards/xai/jobs?content=true` | Implemented | Configured endpoint; live availability not implied. |
| Jobs | Thinking Machines Lab | Ashby: `https://api.ashbyhq.com/posting-api/job-board/thinkingmachines` | Implemented | Configured endpoint; live availability not implied. |
| Code enrichment | GitHub | GitHub API integration | Implemented | Repository association and metrics depend on available links, API access and quota. |
| LLM enrichment | Gemini | Gemini API; model `gemini-2.5-flash` | Implemented, live validation pending | Optional provider; credentials not verified. |
| LLM enrichment | Groq | Groq API; model `llama-3.3-70b-versatile` | Implemented, live validation pending | Optional fallback provider; credentials not verified. |
| LLM enrichment | DeepSeek | DeepSeek API; model `deepseek-chat` | Implemented, live validation pending | Optional fallback provider; credentials not verified. |

## Not implemented or not verified

| Capability / source | Status | Notes |
|---|---|---|
| Google Sheets publishing | Not identified in inspected code | Local CSV and Excel export are implemented. Do not claim a live Google Sheet exists without independent verification. |
| Papers with Code | Not implemented | Source access and terms require separate review. |
| YC company directory | Not implemented | Requires a reviewed source adapter and terms assessment. |
| Crunchbase | Not implemented | Use licensed/API access only. |
| Product Hunt | Not implemented | Official API/access requirements need review. |

## Source activation checklist

Before treating a source as operational for a production run:

- [ ] Confirm the configured endpoint and response format.
- [ ] Review source terms, attribution and applicable access restrictions.
- [ ] Check robots policy where applicable to crawling.
- [ ] Perform a controlled live fetch.
- [ ] Validate timestamps, required fields and canonical URLs.
- [ ] Record fetched, parsed, rejected, inserted and duplicate counts.
- [ ] Record failures without exposing credentials or sensitive data.
- [ ] Confirm that the resulting records pass the data-quality audit.

A source marked Implemented means an adapter or integration exists in code.
It does not by itself mean the source was live-tested during this review.
