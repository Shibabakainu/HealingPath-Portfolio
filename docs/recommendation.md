# How a place reaches the top of the list

For the [reference example](api.md), the user reports stress 7/10, cognitive fatigue 5/10 and social need −2 on a scale from −5 to +5. Their greenery, water and openness preferences are 0.75, 0.50 and 0.25. The trip budget is 60 minutes.

[The scoring functions](../healingpath/recommendation.py) normalize stress and fatigue by dividing by 10 and map social need to [0, 1] with (value + 5) / 10.

| Dimension | Need | Value |
| --- | --- | --- |
| Greenery | 0.6 × fatigue + 0.4 × green preference | 0.60 |
| Water | 0.7 × stress + 0.3 × water preference | 0.64 |
| Tree density | 0.6 × fatigue + 0.4 × stress | 0.58 |
| Quietness | 0.5 × stress + 0.5 × (1 − social need) | 0.70 |
| Openness | Open space preference | 0.25 |

Cosine similarity compares this vector with each annotated spot vector. A zero vector returns zero similarity. When a travel time is available the following factors apply.

```text
time_factor = max(0, 1 - travel_minutes / (1.5 * budget_minutes))
difficulty_factor = 1 - (difficulty / 10) * normalized_fatigue
feasibility = time_factor * difficulty_factor
score = cosine_similarity * feasibility
```

| Rank | Spot | Similarity | Feasibility | Final score |
| --- | --- | ---: | ---: | ---: |
| 1 | Sorakuen Garden | 0.975 | 0.792 | 0.772 |
| 2 | Shukugawa Riverside Greenway | 0.919 | 0.633 | 0.582 |
| 3 | Okusuma Park | 0.982 | 0.550 | 0.540 |

Sorakuen has a 15-minute reference trip and difficulty 1. Okusuma takes 35 reference minutes at difficulty 2. Those differences outweigh the small gap in environmental similarity. All values above are rounded after scoring. The research estimates describe a fixed scenario, not a live journey.

[Eligibility](../healingpath/eligibility.py) limits positive results to six. [Station discovery](../healingpath/discovery.py) separates matches without travel estimates, leaves minutes and final scores null, and sorts those places by similarity. Changing the start of external directions does not rerank results.

Optional [text interpretation](phase_4_3_text_interpretation.md) provides bounded adjustments to the inputs. The Python functions determine the ranking. The weights are research hypotheses and require user evaluation.
