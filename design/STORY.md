When researchers examine a basement membrane under a transmission electron microscope, they are seeing a two-dimensional representation of a three-dimensional biological structure.

Following that structure through an image can be difficult. It curves, becomes faint, approaches neighbouring cellular boundaries and occasionally contains genuine openings.

With serial block-face scanning electron microscopy, researchers can follow these structures through successive layers of tissue, resolving ambiguities such as whether a faint stretch is still membrane, whether two adjacent bands are one boundary or two, and whether an apparent gap is a genuine opening or the sheet leaving the section.

But relating observations across imaging modalities, tracing individual structures and translating those observations into improvements in automated segmentation requires considerable manual investigation and domain expertise.

We developed Interplane, an agent harness that allows AI models to autonomously navigate between TEM and SBF-SEM observations, conduct computational experiments and develop improvements to existing segmentation methods.

For this investigation, we're working with 46 transmission electron micrographs of human lung tissue and a seven-plane serial block-face acquisition.

Starting with an existing segmentation model, Claude Opus 5.5 can examine its predictions, identify recurring uncertainties and investigate potential improvements using the available microscopy data.

Here, for example, the agent is investigating how to distinguish isolated segmentation artifacts from short, genuine stretches of basement membrane.

It examines the distribution of annotated membrane lengths in the SEM acquisition, develops a candidate filtering rule and experimentally evaluates its effect on TEM segmentation.

Through Valency MCP Bond, the agent can retrieve relevant scientific literature to inform its methodology and document the basis for its decisions.

Interplane independently evaluates proposed changes and preserves the observations, experiments and numerical results behind them. Researchers can inspect individual decisions, contribute annotations and pursue alternative approaches alongside their agents.

Our objective is to make this process repeatable across segmentation challenges, allowing agents to exploit complementary imaging data to improve morphological measurements and investigate previously unrecognized biological structures.