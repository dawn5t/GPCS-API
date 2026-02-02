## Transformation
Transform the target plasmids and the reference plasmids into chemically competent E. coli MG1655. Add 0.5 μL of each purified plasmid and 10 μL KCM solution (100 mmol/L KCl, 30 mmol/L CaCl2, 50 mmol/L MgCl2) to 10 μL of thawed chemically competent cells. Incubate mixture on ice for 30 minutes, and then heat shock at 42°C for 45 seconds. Incubate on ice for two minutes, and then add 100 μL room temperature 2x LB media (20 g/L tryptone, 10 g/L yeast extract, and 20 g/L NaCl). Incubate at 37°C with shaking at 220 rpm for one hour. Centrifuge at 3000 g for 1 min to collect cells, then discard the supernate and retain approximately 80 μL lower part of the solution. Gently pipette to resuspend the cells in solution, then plate the cells on LB agar plates containing 50 mg/L kanamycin. Grow plates at 37°C overnight.

## Picking colonies
The day after transformation, pick three single colonies and inoculate into 200 μL of LB media (10 g/L tryptone, 5 g/L yeast extract, and 10 g/L NaCl) with 50 mg/L kanamycin in a U-bottom 96-well plate.

## Pre-culture
Grow single colonies in U-bottom 96-well plates overnight (16 hours) at 37°C and 800 rpm in a microplate shaker incubator; grow also wild type E. coli MG1655 under the same condition as negative controls. 

## Culture without induction
The next day, dilute the overnight cultures 100-fold by adding 1.0 μL of culture into 100 μL of M9-gly media (composition: M9 salts (6.8 g/L Na2HPO4, 3.0 g/L KH2PO4, 1.0 g/L NH4Cl, 0.5 g/L NaCl), 0.2 g/L thiamine hydrochloride, 0.4% glycerol, 2 g/L Casamino acids, 2 mmol/L MgSO4, and 0.1 mmol/L CaCl2) with 50 mg/L kanamycin in a U-bottom 96-well plate. Grow the diluted cultures in a microplate shaker incubator at 37 °C and 800 rpm for two hours.

## Culture with induction
Dilute the cultures by adding 100 μL M9-gly media with inducers (IPTG) and 50 mg/L kanamycin; the concentration of inducers for each sample are listed in the "Condition" column of the experimental data. Grow the cultures containing inducer in a microplate shaker incubator at 37°C and 800 rpm for three hours.

## Measurement
Measure the optical density at 600 nm ("OD600") and the fluorescent intensity of YFP (excitation 500 nm, emission 530 nm; "FLUO500/530") over each well using a microplate reader.

## Calculation
Calculate the promoter strength (in the unit of "RPU") for each sample: 
```
strength = [(FLUO_target - FLUO_WT) / OD_target] / (FLUO_Ref - FLUO_WT) / OD_Ref
```
where "FLUO_target", "FLUO_Ref", and "FLUO_WT" are the fluorescent intensity measured on cells with target plasmids, cells with reference plasmids and wild type cells, respectively; "OD_target" and "OD_Ref" are the OD600 measured on cells with target plasmids and cells with reference plasmids, respectively.
