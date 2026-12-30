# What I want to read

I study mechanistic interpretability of language models. I want papers that explain **what computation a model performs, how its parts work together, and how we can tell**. A paper is especially valuable if it changes the explanation I'd favor or gives me a decisive experiment to run.

Send at most 4 papers a day, only scores of 8 or higher. An empty digest is fine.

## Questions I keep coming back to

- **How do models track entities and retrieve the right information from context?** How does the model bind a person to a location, update that binding, resolve a reference, or track who believes what? What does the query carry forward — a name, a position, a reference to an entity, or the answer itself? I want a general account that works across tasks, from symbolic lists to natural stories. Position is one possible ingredient.
- **How do multiple mechanisms interact?** When do position, lexical matching, and semantic roles agree or compete? What determines which wins? I care about errors like retrieving the wrong entity when they reveal how the system normally works. Take *Mixing Mechanisms* (2510.06182) as background. Give extra weight to work that explains when and how the mechanisms combine.
- **What generalizes across tasks or models?** Can the output of one task's circuit drive another task's computation? Can a causal subspace transfer between models? Does a shared algorithm use different heads in different settings? Look for causal abstraction, interchange interventions, circuit stitching, and tests of which parts transfer independently. A well-controlled failure can pinpoint where two computations diverge.
- **What does a successful intervention actually establish?** Can DAS, patching, steering, or ablation distinguish storing a value from controlling the output? Does an intervention use the pathway the model ordinarily uses? Can we go from an abstract variable to the heads or features implementing it? I especially value concrete counterexamples, controls, or better experiments that expose misleading conclusions.
- **What other computations can we explain this well?** Give equal consideration to a striking mechanism outside entity tracking. Examples include a representation whose geometry predicts the effect of an edit, or an account of how training or fine-tuning creates, combines, or repurposes circuits.

## How to select

**Screen titles broadly.** Conventional labels like “interpretability” may be missing. Keep plausible work on variable binding, working memory, state tracking, coreference, induction, in-context learning, compositionality, representation alignment, and related theory or toy models for abstract review. These are clues, not a checklist.

**Score abstracts selectively.** Ask what the authors actually tested and which explanations the result helps distinguish. In the saved reason, name the strongest finding or the specific limitation that decided the score. Use only what the abstract supports.

- **9–10** — I'd read this closely. It offers a compelling explanation, separates serious alternatives, or exposes a problem that could change how I interpret my own experiments.
- **8** — I'd regret missing this. It makes a concrete advance on one of the questions above, even if it explains only one step. A clever experimental design, theoretical result, or benchmark that isolates previously confounded mechanisms can qualify on its own.
- **4–7** — Related but mostly descriptive. Usually includes probe accuracy, attention maps, shared heads, representation similarity, timing or layer shifts, and benchmark critiques without a clear mechanistic consequence. Work on vision or other modalities belongs here unless the insight transfers directly to my questions.
- **0–3** — Applications, prompt recipes, leaderboard gains, retrieval infrastructure, or efficiency improvements with little insight into model computation.

For calibration, decoding an entity's position alone is usually a 6. Independently varying position, name, and answer so competing accounts predict different outputs, then showing which prediction holds, could be a 9. Likewise, distinguish retrieval from the current context from recall of facts stored in weights. The latter needs its own mechanistic reason to qualify.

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
