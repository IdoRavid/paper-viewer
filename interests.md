# What I want to read

My field is mechanistic interpretability of language models.
Recommend at most 4 papers a day, only those scoring 8 or more. No filler: an empty digest is fine.

## Love (8-10)
- Entity binding, belief tracking, in-context information retrieval
- Competing mechanisms and circuit composition
- Circuit reuse across tasks and models
- Confounds and failure modes in causal interpretability methods (patching, DAS, steering, ablations)
- How mechanisms emerge or change in training and fine-tuning, when the paper explains the mechanism itself
- How models represent specific content (e.g. numbers) internally, when interventions show the structure is causal

## Maybe (4-7)
- Training dynamics that only show where or when a known mechanism appears
- Probing or representation analysis without causal evidence; interpretability benchmarks and their confounds
- Mechanistic work on vision or other non-language models

## Skip (0-3)
- Applications to a specific domain with no insight into the model
- Prompt engineering, leaderboard results, minor efficiency gains

## Papers I liked, and why
The reasons are Claude's reading of my picks, not my own words.
- 2612.47085 False Witnesses: When Irrelevant Facts Change Transformer Answers. Traces wrong-entity retrieval to a specific attention mechanism, with causal evidence.
- 2612.46372 Steering or Storing? Hijacking Latent Thoughts to Test How We Interpret Them. Shows a leading causal method can find a subspace that controls the answer without storing the value.
- 2612.46180 From Weight Sharing to Circuit Reuse. Asks what conditions let a model reuse a circuit.
- 2612.45987 Autoregressive Models Represent Multi-Token Numbers as Place-Scaled Helices ("great"). Finds a structure in each token's hidden state and shows by intervention that it is causal, where earlier work was correlational.

## Papers that were less of a fit
Not ones I would pick first. Score similar ones around 5-7.
- 2612.45995 Early Data Order Shifts Induction Attention Between Layers in Small Transformers
- 2612.47083 Rethinking Evaluation Awareness in LLMs: What are we Measuring? ("meh")
