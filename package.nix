# metric-x as a Nix package. Standard-library Python only, so it's
# pyproject.toml plus the tests.
{ lib, python3Packages }:

python3Packages.buildPythonApplication {
  pname = "metric-x";
  version = "0.1.0";
  pyproject = true;

  src = lib.cleanSource ./.;

  build-system = [ python3Packages.setuptools ];

  checkPhase = ''
    runHook preCheck
    python -m unittest discover -s tests -v
    runHook postCheck
  '';

  # The installed command, not just the modules: draw some frames off-screen
  doInstallCheck = true;
  installCheckPhase = ''
    $out/bin/metric-x --list | grep -q orbital
    COLUMNS=120 LINES=40 $out/bin/metric-x --frames 30 --seed 1 > /dev/null
  '';

  meta = {
    description = "A fake mission-control dashboard for your terminal";
    homepage = "https://github.com/yannf8/metric-x";
    license = lib.licenses.mit;
    mainProgram = "metric-x";
    platforms = lib.platforms.unix;
  };
}
