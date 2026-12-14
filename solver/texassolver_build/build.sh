#!/bin/bash
# Builds TexasSolver's console solver (no GUI, no Qt) from the source checkout.
set -eo pipefail
SRC=${1:?usage: build.sh TEXASSOLVER_SOURCE_DIR [OUT_DIR]}
HERE=$(cd "$(dirname "$0")" && pwd); OUTDIR=${2:-$HERE}
OMP=/opt/homebrew/opt/libomp
OUT=$(mktemp -d)   # (object files)
FILES=(src/Deck.cpp src/Card.cpp src/console.cpp src/GameTree.cpp src/library.cpp
 src/compairer/Dic5Compairer.cpp
 src/nodes/ActionNode.cpp src/nodes/ChanceNode.cpp src/nodes/GameActions.cpp src/nodes/GameTreeNode.cpp src/nodes/ShowdownNode.cpp src/nodes/TerminalNode.cpp
 src/ranges/PrivateCards.cpp src/ranges/PrivateCardsManager.cpp src/ranges/RiverCombs.cpp src/ranges/RiverRangeManager.cpp
 src/runtime/PokerSolver.cpp
 src/solver/BestResponse.cpp src/solver/CfrSolver.cpp src/solver/PCfrSolver.cpp src/solver/Solver.cpp
 src/tools/CommandLineTool.cpp src/tools/GameTreeBuildingSettings.cpp src/tools/lookup8.cpp src/tools/PrivateRangeConverter.cpp src/tools/progressbar.cpp src/tools/Rule.cpp src/tools/StreetSetting.cpp src/tools/utils.cpp
 src/trainable/CfrPlusTrainable.cpp src/trainable/DiscountedCfrTrainable.cpp src/trainable/DiscountedCfrTrainableHF.cpp src/trainable/DiscountedCfrTrainableSF.cpp src/trainable/Trainable.cpp)
FLAGS=(-std=c++17 -O3 -w -Xpreprocessor -fopenmp -I$OMP/include -I$SRC -I$HERE/qtshim)
cd $SRC
pids=()
for f in "${FILES[@]}"; do
  o=$OUT/$(echo $f | tr / _).o
  extra=(); [ "$f" = src/console.cpp ] && extra=(-Dmain_backup=main)   # its entry point is named main_backup in this tree
  clang++ "${FLAGS[@]}" "${extra[@]}" -c $f -o $o & pids+=($!)
done
for p in "${pids[@]}"; do wait $p; done
clang++ $OUT/*.o -L$OMP/lib -lomp -Wl,-rpath,$OMP/lib -o $OUTDIR/console_solver
echo built $OUTDIR/console_solver
