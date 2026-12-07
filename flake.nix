{
  description = "metric-x: a fake mission-control dashboard for your terminal";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-unstable";

  outputs = { self, nixpkgs }:
    let
      forAllSystems = f: nixpkgs.lib.genAttrs
        [ "x86_64-linux" "aarch64-linux" "x86_64-darwin" "aarch64-darwin" ]
        (system: f nixpkgs.legacyPackages.${system});
    in
    {
      packages = forAllSystems (pkgs: rec {
        metric-x = pkgs.callPackage ./package.nix { };
        default = metric-x;
      });

      # `pkgs.metric-x` in your own nixpkgs
      overlays.default = final: prev: {
        metric-x = final.callPackage ./package.nix { };
      };
    };
}
