package com.g1_3.cellsure.domain.version.repository;

import org.springframework.data.jpa.repository.JpaRepository;

import com.g1_3.cellsure.domain.version.entity.FileAsset;

public interface FileAssetRepository extends JpaRepository<FileAsset, Long> {
}
